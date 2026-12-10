"""최신 main의 OpenCLIP·FAISS·파일명 규격을 검증한다. 가중치는 받지 않는다."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
import torch

from database.faiss import FaissManager
from file_loader.document_loader import DocumentLoader
from similarity.document_embedder import DocumentEmbedder


class MainIntegrationTests(unittest.TestCase):
    def test_openclip_batches_body_and_preserves_query_with_separate_progress(self):
        model = Mock()
        model.encode_text.side_effect = lambda tokens: tokens.float()
        tokenizer = Mock(side_effect=lambda texts: torch.tensor([[3., 4.]] * len(texts)))
        tokenizer.context_length = 77
        progress = Mock()
        with patch('connection.translator.translate_ko_to_en') as translate:
            embedder = DocumentEmbedder(model=model, tokenizer=tokenizer,
                                        batch_size=2, progress=progress)
            vectors = embedder.embed_chunks([SimpleNamespace(text=f'page {i}') for i in range(5)])
            self.assertEqual([len(c.args[0]) for c in tokenizer.call_args_list], [2, 2, 1])
            self.assertEqual(vectors.shape, (5, 2))
            self.assertEqual([c.args[0] for c in progress.call_args_list],
                             ['본문 2/5개 분석 중', '본문 4/5개 분석 중', '본문 5/5개 분석 중'])
            progress.reset_mock()
            embedder.encode_query(' 한국어 검색 ')
            tokenizer.assert_called_with(['한국어 검색'])
            progress.assert_not_called()
            translate.assert_not_called()

    def test_invalid_openclip_batch_size_does_not_load_weights(self):
        with patch('similarity.document_embedder.open_clip.create_model_and_transforms') as load:
            with self.assertRaises(ValueError):
                DocumentEmbedder(batch_size=0)
            load.assert_not_called()

    def test_original_text_api_preserves_rows_and_query_dimension(self):
        model = Mock()
        model.encode_text.side_effect = lambda tokens: tokens.float()
        tokenizer = Mock(side_effect=lambda texts: torch.tensor([[3., 4.]] * len(texts)))
        with patch('similarity.document_embedder.torch.cuda.is_available', return_value=False), \
             patch('similarity.document_embedder.open_clip.create_model_and_transforms') as load:
            embedder = DocumentEmbedder(model=model, tokenizer=tokenizer)
            chunks = [SimpleNamespace(text=f'page {i}') for i in range(5)]
            vectors = embedder.embed_chunks(chunks)
            self.assertEqual([len(call.args[0]) for call in tokenizer.call_args_list], [5])
            self.assertEqual(vectors.shape, (5, 2))
            self.assertEqual(vectors.dtype, np.float32)
            np.testing.assert_allclose(vectors, [[0.6, 0.8]] * 5)
            self.assertEqual(embedder.encode_query('query').shape, (1, 2))
            self.assertIsNone(embedder.encode_query(' '))
            self.assertIsNone(embedder.embed_chunks([SimpleNamespace(text=' ')]))
            load.assert_not_called()


    def test_faiss_returns_raw_scores_without_a_floor_for_both_indices(self):
        index = FaissManager(2, 2)
        chunks = [SimpleNamespace(file_name='a', file_path='/a', page_number=1),
                  SimpleNamespace(file_name='b', file_path='/b', page_number=1)]
        for add, search in ((index.add_documents, index.search_documents),
                            (index.add_images, index.search_images)):
            add([[1., 0.], [-1., 0.]], chunks)
            hits = search([[1., 0.]])
            self.assertEqual(len(hits), 2)
            self.assertAlmostEqual(hits[0]['score'], 1.)
            self.assertAlmostEqual(hits[1]['score'], -1.)

    def test_loader_normalizes_url_encoded_decomposed_korean_name(self):
        self.assertEqual(DocumentLoader()._get_clean_filename('%E1%84%80%E1%85%A1.pdf'), '가.pdf')
