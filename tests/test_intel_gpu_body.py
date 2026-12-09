"""GPU 선택·CPU 대체·기존 번역과 GPU 출력 메모리 수명 확인."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import numpy as np
import torch

from connection.intel_gpu_body import IntelGpuBody
from connection.sentence_document_embedder import SentenceDocumentEmbedder


class IntelGpuBodyTests(unittest.TestCase):
    def test_injected_model_keeps_existing_torch_path(self):
        model = Mock()
        with patch('connection.intel_gpu_body.IntelGpuBody') as gpu:
            body = SentenceDocumentEmbedder(model=model)
        self.assertEqual(body.backend, 'torch')
        gpu.assert_not_called()

    def test_gpu_unavailable_keeps_original_forward(self):
        model = Mock(device=torch.device('cpu'))
        original = model.forward
        with patch('connection.sentence_document_embedder.SentenceTransformer', return_value=model), \
             patch('connection.intel_gpu_body.IntelGpuBody', side_effect=RuntimeError('GPU 없음')):
            body = SentenceDocumentEmbedder()
            self.assertEqual(body.backend, 'torch')
            self.assertIs(body.model.forward, original)
            self.assertEqual(body.gpu_error, 'GPU 없음')
            with self.assertRaisesRegex(RuntimeError, 'GPU 없음'):
                SentenceDocumentEmbedder(use_gpu=True)

    def test_gpu_forward_is_selected_without_changing_query_translation(self):
        model = Mock()
        model.encode.return_value = np.ones((1, 768), dtype=np.float32)
        runtime = Mock()
        with patch('connection.intel_gpu_body.IntelGpuBody', return_value=runtime), \
             patch('similarity.document_embedder.translate_ko_to_en', return_value='a cat') as translate:
            body = SentenceDocumentEmbedder(model=model, use_gpu=True)
            body.encode_query(' 고양이 ')
        translate.assert_called_once_with('고양이')
        self.assertIs(model.forward, runtime.forward)
        self.assertEqual(body.backend, 'openvino-gpu-fp32')
        self.assertEqual(model.encode.call_args.args[0], ['a cat'])
        self.assertTrue(model.encode.call_args.kwargs['normalize_embeddings'])

    def test_padding_preserves_tokens_masks_and_original_features(self):
        runtime = object.__new__(IntelGpuBody)
        runtime.limit, runtime.pad_id = 8, 1
        captured = []
        buffer = np.array([[3., 4.]], dtype=np.float32)
        class Compiled:
            def output(self, index): return 'vectors'
            def __call__(self, inputs):
                captured.append(inputs)
                return {'vectors': buffer}
        runtime.compiled = Compiled()
        features = dict(input_ids=torch.tensor([[7, 8, 9]]),
                        attention_mask=torch.tensor([[1, 1, 0]]),
                        token_type_ids=torch.tensor([[0, 0, 0]]), modality='text')
        result = runtime.forward(features)
        np.testing.assert_array_equal(captured[0]['input_ids'], [[7, 8, 9, 1, 1, 1, 1, 1]])
        np.testing.assert_array_equal(captured[0]['attention_mask'], [[1, 1, 0, 0, 0, 0, 0, 0]])
        self.assertIs(result['attention_mask'], features['attention_mask'])
        self.assertEqual(result['modality'], 'text')
        self.assertEqual(result['sentence_embedding'].dtype, torch.float32)
        buffer[:] = 0
        torch.testing.assert_close(result['sentence_embedding'], torch.tensor([[3., 4.]]))
