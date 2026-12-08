"""기존 문장 모델의 FP32 계산을 CPU ONNX 그래프로 실행한다."""
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch


class _SentenceGraph(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, input_ids, attention_mask, token_type_ids):
        features = dict(input_ids=input_ids, attention_mask=attention_mask,
                        token_type_ids=token_type_ids)
        embedding = self.model(features)['sentence_embedding']
        return torch.nn.functional.normalize(embedding, p=2, dim=1)


class OnnxBodyEncoder:
    def __init__(self, model, directory):
        import onnxruntime as ort
        self.model = model
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        # 가중치와 풀링 설정이 다른 그래프를 재사용하지 않는다.
        digest = sha256(b'body-fp32-opset17-v1')
        for name, module in model.named_children():
            digest.update(name.encode())
            digest.update(json.dumps(module.get_config_dict(), sort_keys=True).encode())
        for name, value in model.state_dict().items():
            if value.is_floating_point() and value.dtype != torch.float32:
                raise ValueError('본문 ONNX는 FP32 모델만 지원한다.')
            digest.update(name.encode())
            digest.update(str((value.dtype, tuple(value.shape))).encode())
            digest.update(value.detach().cpu().contiguous().numpy().tobytes())
        for package in ('torch', 'transformers', 'sentence-transformers', 'onnx', 'onnxruntime'):
            digest.update(f'{package}={version(package)}'.encode())
        self.path = directory / (digest.hexdigest() + '.onnx')
        options = ort.SessionOptions()
        options.intra_op_num_threads = torch.get_num_threads()
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        # 이미지 분석 중에는 본문 모델의 대기 스레드가 CPU를 점유하지 않는다.
        options.add_session_config_entry('session.intra_op.allow_spinning', '0')
        if not self.path.exists():
            self._export()
        try:
            self.session = ort.InferenceSession(str(self.path), sess_options=options,
                                               providers=['CPUExecutionProvider'])
        except ort.capi.onnxruntime_pybind11_state.Fail:
            self._export()  # 손상된 그래프는 원래 가중치에서 다시 만든다.
            self.session = ort.InferenceSession(str(self.path), sess_options=options,
                                               providers=['CPUExecutionProvider'])
        self.inputs = [item.name for item in self.session.get_inputs()]

    def _features(self, texts):
        prepare = getattr(self.model, 'preprocess', None) or self.model.tokenize
        return prepare(texts)

    def _export(self):
        from onnxruntime.transformers.optimizer import optimize_model
        from onnxruntime.transformers.fusion_options import FusionOptions
        transformer = self.model[0].auto_model
        config = transformer.config
        attention = config._attn_implementation
        inputs = self._features(['본문 모델 준비', 'document'])
        names = ['input_ids', 'attention_mask', 'token_type_ids']
        # 파일 완성 전 실패해도 기존 그래프를 덮어쓰지 않는다.
        with TemporaryDirectory(dir=self.path.parent) as folder:
            graph = Path(folder) / 'body.onnx'
            try:
                transformer.set_attn_implementation('eager')
                with torch.inference_mode():
                    torch.onnx.export(_SentenceGraph(self.model), tuple(inputs[k] for k in names),
                        str(graph), input_names=names, output_names=['sentence_embedding'],
                        dynamic_axes={**{k: {0: 'batch', 1: 'sequence'} for k in names},
                                      'sentence_embedding': {0: 'batch'}},
                        opset_version=17, dynamo=False, external_data=False)
            finally:
                transformer.set_attn_implementation(attention)
            fusion = FusionOptions('bert')
            fusion.enable_gelu_approximation = False
            optimized = optimize_model(str(graph), model_type='bert',
                num_heads=config.num_attention_heads, hidden_size=config.hidden_size,
                optimization_options=fusion, opt_level=0)
            optimized.save_model_to_file(str(graph))
            os.replace(graph, self.path)

    def encode(self, texts, batch_size):
        if not texts:
            return np.empty((0, self.model.get_sentence_embedding_dimension()), dtype=np.float32)
        # 기존 encode와 같은 길이 정렬·배치 크기·원래 순서 복원.
        order = np.argsort([-len(text) for text in texts])
        vectors = []
        for start in range(0, len(order), batch_size):
            features = self._features([texts[i] for i in order[start:start + batch_size]])
            output = self.session.run(['sentence_embedding'],
                {key: features[key].cpu().numpy() for key in self.inputs})[0]
            vectors.extend(output)
        return np.asarray(vectors, dtype=np.float32)[np.argsort(order)]
