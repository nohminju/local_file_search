"""본문 백엔드 선택·배치 복원·번역 유지·그래프 재사용 기준 검증."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch
import numpy as np
import torch

from connection.onnx_body import OnnxBodyEncoder, _SentenceGraph
from connection.sentence_document_embedder import SentenceDocumentEmbedder
from connection.analysis_cache import build_cache_profile


class OnnxBodyTests(unittest.TestCase):
    def test_forced_onnx_keeps_parent_translation_and_body_runtime(self):
        runtime = Mock()
        runtime.encode.return_value = np.ones((1, 768), dtype=np.float32)
        with patch('connection.onnx_body.OnnxBodyEncoder', return_value=runtime), \
             patch('similarity.document_embedder.translate_ko_to_en', return_value='a cat') as translate:
            encoder = SentenceDocumentEmbedder(model=Mock(), backend='onnx', graph_directory='graphs')
            encoder.embed_chunks([SimpleNamespace(text='본문')])
            encoder.encode_query(' 고양이 ')
        translate.assert_called_once_with('고양이')
        self.assertEqual(runtime.encode.call_args_list[0].args, (['본문'], 8))
        runtime.encode.assert_called_with(['a cat'], 8)
        self.assertEqual(encoder.backend, 'onnx-fp32')

    def test_optional_backend_failure_uses_torch_and_forced_failure_is_visible(self):
        model = Mock(device=SimpleNamespace(type='cpu'))
        with patch('connection.sentence_document_embedder.SentenceTransformer', return_value=model), \
             patch('connection.onnx_body.OnnxBodyEncoder', side_effect=ImportError('not installed')):
            with self.assertWarnsRegex(RuntimeWarning, 'PyTorch'):
                encoder = SentenceDocumentEmbedder()
            self.assertEqual(encoder.backend, 'torch')
            self.assertIsNone(encoder.runtime)
            with self.assertRaises(ImportError):
                SentenceDocumentEmbedder(backend='onnx')

    def test_cuda_auto_and_injected_models_keep_torch(self):
        model = Mock(device=SimpleNamespace(type='cuda'))
        with patch('connection.sentence_document_embedder.SentenceTransformer', return_value=model), \
             patch('connection.onnx_body.OnnxBodyEncoder') as runtime:
            self.assertEqual(SentenceDocumentEmbedder().backend, 'torch')
            self.assertEqual(SentenceDocumentEmbedder(model=model).backend, 'torch')
            runtime.assert_not_called()

    def test_length_sorting_restores_original_order_and_last_short_batch(self):
        runtime = object.__new__(OnnxBodyEncoder)
        runtime.model = Mock()
        runtime.inputs = ['input_ids', 'attention_mask']
        def features(texts):
            return dict(input_ids=torch.tensor([[int(s[0])] for s in texts]),
                        attention_mask=torch.ones((len(texts), 1), dtype=torch.long))
        runtime.model.preprocess.side_effect = features
        runtime.session = Mock()
        runtime.session.run.side_effect = lambda outputs, inputs: [inputs['input_ids'].astype(np.float32)]
        values = runtime.encode(['1', '22222', '333', '44', '5555'], 2)
        np.testing.assert_array_equal(values[:, 0], [1, 2, 3, 4, 5])
        self.assertEqual([len(call.args[1]['input_ids']) for call in runtime.session.run.call_args_list], [2, 2, 1])

    def test_graph_uses_model_pooling_and_normalizes_embedding(self):
        model = Mock(return_value={'sentence_embedding': torch.tensor([[3., 4.]])})
        ids, mask, types = torch.tensor([[1, 2]]), torch.tensor([[1, 0]]), torch.zeros((1, 2), dtype=torch.long)
        actual = _SentenceGraph(model)(ids, mask, types)
        torch.testing.assert_close(actual, torch.tensor([[.6, .8]]))
        self.assertIs(model.call_args.args[0]['attention_mask'], mask)

    def test_weight_change_selects_different_graph_without_overwriting_previous(self):
        class Model(torch.nn.Sequential):
            pass
        class Module(torch.nn.Linear):
            def get_config_dict(self):
                return {'pooling': 'mean'}
        model = Model(Module(2, 2))
        ort = SimpleNamespace(SessionOptions=Mock(), ExecutionMode=SimpleNamespace(ORT_SEQUENTIAL=0),
            GraphOptimizationLevel=SimpleNamespace(ORT_ENABLE_ALL=99),
            InferenceSession=Mock(return_value=Mock(get_inputs=lambda: [])))
        with TemporaryDirectory() as folder, patch.dict('sys.modules', onnxruntime=ort), \
             patch('connection.onnx_body.version', return_value='test'), \
             patch.object(OnnxBodyEncoder, '_export', autospec=True) as export:
            export.side_effect = lambda runtime: runtime.path.write_bytes(b'complete graph')
            first = OnnxBodyEncoder(model, folder)
            same = OnnxBodyEncoder(model, folder)
            self.assertEqual(first.path, same.path)
            self.assertEqual(export.call_count, 1)
            with torch.no_grad():
                model[0].weight[0, 0] += 1
            changed = OnnxBodyEncoder(model, folder)
            self.assertNotEqual(changed.path, first.path)
            self.assertEqual(first.path.read_bytes(), b'complete graph')

    def test_runtime_change_invalidates_analysis_cache(self):
        root = Path(__file__).resolve().parents[1]
        self.assertNotEqual(build_cache_profile(root, {'body_backend': 'torch'}),
                            build_cache_profile(root, {'body_backend': 'onnx-fp32'}))

    def test_export_failure_preserves_previous_graph_and_restores_attention(self):
        # 선택 패키지가 없는 개발 환경에서도 단위 검증 가능.
        optimizer = SimpleNamespace(optimize_model=Mock())
        fusion = SimpleNamespace(FusionOptions=Mock())
        with TemporaryDirectory() as folder, \
             patch.dict('sys.modules', {'onnxruntime.transformers.optimizer': optimizer,
                                       'onnxruntime.transformers.fusion_options': fusion}), \
             patch('torch.onnx.export', side_effect=RuntimeError('export failed')):
            runtime = object.__new__(OnnxBodyEncoder)
            runtime.path = Path(folder) / 'body.onnx'
            runtime.path.write_bytes(b'previous graph')
            runtime.model = MagicMock()
            transformer = runtime.model[0].auto_model
            transformer.config._attn_implementation = 'sdpa'
            runtime.model.preprocess.return_value = {key: torch.ones((2, 2), dtype=torch.long)
                for key in ('input_ids', 'attention_mask', 'token_type_ids')}
            with self.assertRaisesRegex(RuntimeError, 'export failed'):
                runtime._export()
            self.assertEqual(runtime.path.read_bytes(), b'previous graph')
            transformer.set_attn_implementation.assert_any_call('eager')
            self.assertEqual(transformer.set_attn_implementation.call_args.args, ('sdpa',))
            self.assertEqual(list(Path(folder).iterdir()), [runtime.path])
