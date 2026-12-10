"""분석 진행 알림과 이미지 메모리 보관을 실제 인덱스로 확인한다."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from app import build_service
from connection.service import DocumentSearch
from database.faiss import FaissManager
from file_loader.document_loader import DocumentLoader


class AnalysisProgressTests(TestCase):
    def test_image_metadata_does_not_retain_pixels_or_call_crops(self):
        with TemporaryDirectory() as folder:
            Image.new('RGB', (120, 120)).save(Path(folder) / 'image.png')
            encoder = Mock()
            encoder.encode_batch.return_value = np.array([[1., 0.]])
            index = FaissManager(doc_dim=2, img_dim=2)
            index.add_images = Mock(wraps=index.add_images)
            service = DocumentSearch(DocumentLoader(), encoder, encoder,
                                     Mock(), Mock(), Mock(), index)
            progress = Mock()
            documents, failures = service.analyze(folder, progress=progress)
            self.assertEqual(len(documents), 1)
            self.assertEqual(failures, [])
            self.assertEqual(index.indices['img'].ntotal, 1)
            chunks = index.add_images.call_args.args[1]
            self.assertTrue(all(chunk.image is None for chunk in chunks))
            encoder.encode_with_crops.assert_not_called()
            messages = [call.args[0] for call in progress.call_args_list]
            self.assertTrue(any('[1/1] image.png' in message for message in messages))
            self.assertTrue(any('이미지 1개 분석' in message for message in messages))

    def test_ocr_can_be_enabled_explicitly(self):
        with patch('app.ImageEncoder'), patch('app.KoreanTextEncoder'), \
             patch('app.open_clip.get_tokenizer'), patch('app.SentenceDocumentEmbedder') as body, \
             patch('app.DocumentTextPreparer'), patch('app.OCRExtractor') as ocr, \
             patch('app.Repository'), patch('app.FaissManager'):
            progress = Mock()
            body.return_value.backend = 'torch'
            service = build_service(enable_ocr=True, progress=progress)
            try:
                ocr.assert_called_once_with()
                self.assertIs(service.ocr_extractor, ocr.return_value)
                self.assertTrue(any('OCR 모델' in call.args[0] for call in progress.call_args_list))
            finally:
                service.session_directory.cleanup()
