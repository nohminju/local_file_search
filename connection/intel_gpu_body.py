"""같은 문장 모델의 FP32 forward만 Intel GPU에서 실행한다."""
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import torch

from connection.analysis_cache import _source_fingerprint


class _SentenceGraph(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, input_ids, attention_mask, token_type_ids):
        features = dict(input_ids=input_ids, attention_mask=attention_mask,
                        token_type_ids=token_type_ids)
        return self.model(features)['sentence_embedding']


class IntelGpuBody:
    INPUTS = ('input_ids', 'attention_mask', 'token_type_ids')

    def __init__(self, model, directory, batch_size):
        import openvino as ov
        core = ov.Core()
        if not any(device.startswith('GPU') for device in core.available_devices):
            raise RuntimeError('사용 가능한 Intel GPU가 없다.')
        self.limit = model.max_seq_length
        self.pad_id = model.tokenizer.pad_token_id
        digest = sha256(_source_fingerprint(__file__).encode())
        digest.update(model[0].auto_model.config.to_json_string(use_diff=False).encode())
        digest.update(str((self.limit, self.pad_id, batch_size)).encode())
        for name, module in model.named_children():
            digest.update(name.encode())
            digest.update(json.dumps(module.get_config_dict(), sort_keys=True).encode())
        for name, tensor in model.state_dict().items():
            if tensor.is_floating_point() and tensor.dtype != torch.float32:
                raise ValueError('Intel GPU 본문 분석은 FP32 모델만 지원한다.')
            digest.update(name.encode())
            digest.update(str((tensor.dtype, tuple(tensor.shape))).encode())
            digest.update(tensor.detach().cpu().contiguous().numpy().tobytes())
        for package in ('torch', 'transformers', 'sentence-transformers', 'openvino'):
            digest.update(f'{package}={version(package)}'.encode())
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.graph_directory = directory / digest.hexdigest()
        self.cache_hit = self.graph_directory.is_dir()
        if not self.cache_hit:
            prepare = getattr(model, 'preprocess', None) or model.tokenize
            features = prepare(['본문 모델 준비', 'document'])
            with TemporaryDirectory(dir=directory) as temporary:
                temporary = Path(temporary)
                converted = ov.convert_model(_SentenceGraph(model).eval(),
                    example_input=tuple(features[name] for name in self.INPUTS))
                for port, name in zip(converted.inputs, self.INPUTS):
                    port.get_tensor().set_names({name})
                converted.reshape({name: ov.PartialShape([ov.Dimension(1, batch_size), self.limit])
                                   for name in self.INPUTS})
                # serialize는 FP16 가중치 압축 없이 원래 FP32 값을 저장한다.
                ov.serialize(converted, str(temporary / 'body.xml'))
                try:
                    os.replace(temporary, self.graph_directory)
                except FileExistsError:
                    if not (self.graph_directory / 'body.xml').is_file():
                        raise
        converted = core.read_model(str(self.graph_directory / 'body.xml'))
        if any(node.get_element_type().is_real() and node.get_element_type() != ov.Type.f32
               for node in converted.get_ops() if node.get_type_name() == 'Constant'):
            raise ValueError('FP32가 아닌 가중치가 들어 있다.')
        self.compiled = core.compile_model(converted, 'GPU', {
            'INFERENCE_PRECISION_HINT': ov.Type.f32,
            'PERFORMANCE_HINT': 'LATENCY', 'NUM_STREAMS': '1',
            'CACHE_DIR': str(self.graph_directory / 'compiled'),
        })
        if self.compiled.get_property('INFERENCE_PRECISION_HINT') != ov.Type.f32:
            raise ValueError('FP32 실행을 준비하지 못했다.')
        self.devices = list(self.compiled.get_property('EXECUTION_DEVICES'))
        if not self.devices or not all(device.startswith('GPU') for device in self.devices):
            raise ValueError('GPU 실행 장치를 확인하지 못했다.')

    def forward(self, features, **kwargs):
        # 원래 토큰·마스크를 유지하고 GPU 입력 모양에 필요한 뒤쪽 패딩만 추가.
        inputs = {name: torch.nn.functional.pad(features[name],
                    (0, self.limit - features[name].shape[1]),
                    value=self.pad_id if name == 'input_ids' else 0).cpu().numpy()
                  for name in self.INPUTS}
        vectors = self.compiled(inputs)[self.compiled.output(0)].copy()
        # 정렬·정규화·원래 순서 복원은 기존 SentenceTransformer.encode에서 처리.
        return dict(features, sentence_embedding=torch.from_numpy(vectors))
