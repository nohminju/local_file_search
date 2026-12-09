"""실제 파일·SQLite·FAISS로 분석 결과 재사용과 캐시 정합성을 검증한다."""
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from connection.analysis_cache import AnalysisCache, build_cache_profile
from connection.service import DocumentSearch
from connection.sentence_document_embedder import SentenceDocumentEmbedder
from database.faiss import FaissManager
from database.manager import Repository
from file_encoder.document_encoder import DocumentEncoder
from file_loader.document_loader import DocumentLoader


class TextModel:
    def eval(self):
        return self

    def encode(self, texts, **kwargs):
        return np.array([[1., 0.] if 'apple' in text else [0., 1.] for text in texts], dtype=np.float32)


class IncrementalAnalysisTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / '한글 자료'
        self.folder.mkdir()
        self.cache_dir = self.root / '한글 캐시'
        self.number = 0

    def make_service(self, profile='profile-v1', *, ocr=False):
        self.number += 1
        loader = Mock(wraps=DocumentLoader())
        encoder = Mock()
        encoder.encode_batch.side_effect = lambda images: np.array(
            [[1., 0.] if image.getpixel((0, 0))[0] > 200 else [0., 1.]
             for image in images], dtype=np.float32)
        body = SentenceDocumentEmbedder(model=Mock(wraps=TextModel()))
        query = Mock()
        query.encode_text.return_value = np.array([[1., 0.]])
        extractor = Mock() if ocr else None
        if extractor is not None:
            extractor.extract.return_value = 'apple OCR'
        return DocumentSearch(
            loader, encoder, DocumentEncoder(encoder), body, query,
            Repository(str(self.root / f'live-{self.number}.db')), FaissManager(2, 2),
            ocr_extractor=extractor,
            analysis_cache=AnalysisCache(self.cache_dir, profile, doc_dim=2, img_dim=2))

    def make_pptx(self, path, text, picture=False):
        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text = text
        if picture:
            memory = BytesIO()
            Image.new('RGB', (120, 120), 'blue').save(memory, format='PNG')
            memory.seek(0)
            slide.shapes.add_picture(memory, Inches(1), Inches(3), width=Inches(1))
        presentation.save(path)

    def samples(self):
        self.make_pptx(self.folder / 'lesson.pptx', 'apple lesson', picture=True)
        Image.new('RGB', (120, 120), 'red').save(self.folder / 'photo.png', compress_level=0)
        Image.new('RGB', (120, 120), 'blue').save(self.folder / 'scan.pdf', format='PDF')

    def warm_start(self, *, ocr=False, profile='profile-v1'):
        self.samples()
        cold = self.make_service(profile, ocr=ocr)
        cold.analyze(self.folder)
        return cold

    def test_new_service_reuses_all_vectors_metadata_and_search_results(self):
        cold = self.warm_start(ocr=True)
        warm = self.make_service(ocr=True)
        cache_path = cold.analysis_cache.path_for(self.folder)
        cache_mtime = cache_path.stat().st_mtime_ns
        warm.loader.process_file.side_effect = AssertionError('변경 없는 파일을 다시 읽었습니다.')
        documents, failures = warm.analyze(self.folder)
        self.assertEqual((len(documents), len(failures)), (3, 0))
        self.assertEqual(warm.analysis_stats['reused'], 3)
        self.assertEqual(warm.analysis_stats['analyzed'], 0)
        self.assertEqual(cache_path.stat().st_mtime_ns, cache_mtime)
        warm.image_encoder.encode_batch.assert_not_called()
        warm.document_embedder.model.encode.assert_not_called()
        warm.ocr_extractor.extract.assert_not_called()
        self.assertEqual(cold.vector_index.chunk_metas, warm.vector_index.chunk_metas)
        for key in ('doc', 'img'):
            left, right = cold.vector_index.indices[key], warm.vector_index.indices[key]
            np.testing.assert_allclose(left.reconstruct_n(), right.reconstruct_n(), atol=1e-7)
        for mode in ('documents', 'images', 'hybrid'):
            left = [(info.file_path, score, hit.source) for hit in cold.search('apple', mode=mode)
                    for info, score in [hit]]
            right = [(info.file_path, score, hit.source) for hit in warm.search('apple', mode=mode)
                     for info, score in [hit]]
            self.assertEqual(left, right)

    def test_content_change_is_detected_even_with_same_size_and_mtime(self):
        self.warm_start()
        photo = self.folder / 'photo.png'
        previous = photo.stat()
        Image.new('RGB', (120, 120), 'green').save(photo, compress_level=0)
        self.assertEqual(photo.stat().st_size, previous.st_size)
        os.utime(photo, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        warm = self.make_service()
        warm.analyze(self.folder)
        self.assertEqual((warm.analysis_stats['reused'], warm.analysis_stats['analyzed']), (2, 1))
        self.assertEqual([Path(call.args[0]).name for call in warm.loader.process_file.call_args_list],
                         ['photo.png'])
        warm.document_embedder.model.encode.assert_not_called()
        position = next(i for i, meta in enumerate(warm.vector_index.chunk_metas['img'])
                        if meta['file_name'] == 'photo.png')
        np.testing.assert_array_equal(warm.vector_index.indices['img'].reconstruct(position), [0., 1.])

    def test_only_new_file_is_loaded_and_embedded(self):
        self.warm_start()
        self.make_pptx(self.folder / 'added.pptx', 'banana added')
        warm = self.make_service()
        warm.analyze(self.folder)
        self.assertEqual((warm.analysis_stats['reused'], warm.analysis_stats['analyzed']), (3, 1))
        self.assertEqual([Path(call.args[0]).name for call in warm.loader.process_file.call_args_list],
                         ['added.pptx'])
        warm.image_encoder.encode_batch.assert_not_called()
        self.assertEqual(warm.document_embedder.model.encode.call_args.args[0], ['banana added'])

    def test_timestamp_only_change_updates_metadata_without_inference(self):
        self.warm_start()
        photo = self.folder / 'photo.png'
        stat = photo.stat()
        os.utime(photo, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
        warm = self.make_service()
        documents, _ = warm.analyze(self.folder)
        self.assertEqual((warm.analysis_stats['reused'], warm.analysis_stats['analyzed']), (3, 0))
        warm.loader.process_file.assert_not_called()
        warm.image_encoder.encode_batch.assert_not_called()
        warm.document_embedder.model.encode.assert_not_called()
        cached = warm.analysis_cache.load(self.folder)[str(photo)].info
        current = next(info for info in documents if info.file_path == str(photo))
        self.assertEqual(cached.updated_at, current.updated_at)

    def test_file_changed_during_loading_is_not_cached_as_success(self):
        self.warm_start()
        added = self.folder / 'added.png'
        Image.new('RGB', (120, 120), 'red').save(added)
        warm = self.make_service()
        loader = DocumentLoader()
        def changing_loader(path):
            chunks = loader.process_file(path)
            Image.new('RGB', (121, 120), 'green').save(path)
            return chunks
        warm.loader.process_file.side_effect = changing_loader
        documents, failures = warm.analyze(self.folder)
        self.assertEqual((len(documents), len(failures)), (3, 1))
        self.assertIn('분석 도중 파일이 변경', failures[0][1])
        self.assertNotIn(str(added), warm.analysis_cache.load(self.folder))

    def test_deleted_file_leaves_neither_index_nor_saved_snapshot(self):
        self.warm_start()
        deleted = self.folder / 'scan.pdf'
        deleted.unlink()
        warm = self.make_service()
        documents, _ = warm.analyze(self.folder)
        self.assertEqual(len(documents), 2)
        self.assertEqual((warm.analysis_stats['deleted'], warm.analysis_stats['analyzed']), (1, 0))
        self.assertNotIn(str(deleted), warm.file_ids)
        self.assertNotIn(str(deleted), warm.analysis_cache.load(self.folder))
        self.assertTrue(all(meta['file_path'] != str(deleted)
                            for metas in warm.vector_index.chunk_metas.values() for meta in metas))

    def test_empty_folder_removes_all_previous_results(self):
        self.warm_start()
        for path in self.folder.iterdir():
            path.unlink()
        warm = self.make_service()
        self.assertEqual(warm.analyze(self.folder), ([], []))
        self.assertEqual(warm.analysis_stats['deleted'], 3)
        self.assertEqual(warm.analysis_cache.load(self.folder), {})
        self.assertEqual(warm.search('apple'), [])

    def test_repeated_pdf_images_keep_both_files_and_ocr_connections(self):
        for name in ('first.pdf', 'second.pdf'):
            Image.new('RGB', (120, 120), 'blue').save(self.folder / name, format='PDF')
        service = self.make_service(ocr=True)
        documents, failures = service.analyze(self.folder)
        self.assertEqual((len(documents), len(failures)), (2, 0))
        service.image_encoder.encode_batch.assert_called_once()
        self.assertEqual(len(service.image_encoder.encode_batch.call_args.args[0]), 1)
        self.assertEqual(service.ocr_extractor.extract.call_count, 2)
        self.assertEqual(len(service.vector_index.chunk_metas['img']), 2)
        self.assertEqual(len(service.vector_index.chunk_metas['doc']), 2)
        self.assertEqual({hit.file_name for hit, _ in service.search('apple', mode='documents')},
                         {'first.pdf', 'second.pdf'})

    def test_ocr_or_model_profile_change_reanalyzes_every_file(self):
        self.warm_start()
        changed = self.make_service('profile-ocr-on', ocr=True)
        changed.analyze(self.folder)
        self.assertEqual((changed.analysis_stats['reused'], changed.analysis_stats['analyzed']), (0, 3))
        self.assertEqual(changed.ocr_extractor.extract.call_count, 3)
        warm = self.make_service('profile-ocr-on', ocr=True)
        warm.analyze(self.folder)
        self.assertEqual(warm.analysis_stats['reused'], 3)
        warm.ocr_extractor.extract.assert_not_called()

    def test_model_revision_change_invalidates_saved_results(self):
        model = self.root / 'model'
        (model / 'refs').mkdir(parents=True)
        revision = model / 'refs' / 'main'
        revision.write_text('revision-one', encoding='utf-8')
        source = Path(__file__).resolve().parents[1]
        first = build_cache_profile(source, {'ocr': False}, [model])
        self.warm_start(profile=first)
        revision.write_text('revision-two', encoding='utf-8')
        second = build_cache_profile(source, {'ocr': False}, [model])
        self.assertNotEqual(first, second)
        changed = self.make_service(second)
        changed.analyze(self.folder)
        self.assertEqual(changed.analysis_stats['reused'], 0)

    def test_model_error_preserves_previous_snapshot_for_retry(self):
        cold = self.warm_start()
        cache_path = cold.analysis_cache.path_for(self.folder)
        previous = cache_path.read_bytes()
        Image.new('RGB', (120, 120), 'green').save(self.folder / 'photo.png')
        failing = self.make_service()
        failing.image_encoder.encode_batch.side_effect = RuntimeError('model failed')
        with self.assertRaisesRegex(RuntimeError, 'model failed'):
            failing.analyze(self.folder)
        self.assertEqual(cache_path.read_bytes(), previous)
        retry = self.make_service()
        retry.analyze(self.folder)
        self.assertEqual((retry.analysis_stats['reused'], retry.analysis_stats['analyzed']), (2, 1))

    def test_atomic_replace_failure_preserves_previous_snapshot(self):
        cold = self.warm_start()
        cache = cold.analysis_cache
        cache_path = cache.path_for(self.folder)
        previous = cache_path.read_bytes()
        entries = list(cache.load(self.folder).values())
        with patch('connection.analysis_cache.os.replace', side_effect=OSError('disk failed')):
            with self.assertRaisesRegex(OSError, 'disk failed'):
                cache.save(self.folder, entries)
        self.assertEqual(cache_path.read_bytes(), previous)
        self.assertEqual(list(self.cache_dir.glob('*.tmp')), [])

    def test_corrupt_snapshot_rebuilds_and_can_be_reused(self):
        cold = self.warm_start()
        cold.analysis_cache.path_for(self.folder).write_bytes(b'broken snapshot')
        rebuilt = self.make_service()
        rebuilt.analyze(self.folder)
        self.assertEqual(rebuilt.analysis_stats['analyzed'], 3)
        warm = self.make_service()
        warm.analyze(self.folder)
        self.assertEqual(warm.analysis_stats['reused'], 3)

    def test_corrupt_vectors_reanalyze_only_affected_file(self):
        cold = self.warm_start()
        path = cold.analysis_cache.path_for(self.folder)
        with np.load(path, allow_pickle=False) as archive:
            arrays = {key: archive[key].copy() for key in archive.files}
        metadata = json.loads(arrays['metadata'].tobytes().decode('utf-8'))
        damaged = metadata['files'][0]
        arrays[damaged['document_key']] = np.zeros((999, 2), dtype=np.float32)
        with path.open('wb') as stream:
            np.savez_compressed(stream, **arrays)
        repaired = self.make_service()
        repaired.analyze(self.folder)
        self.assertEqual((repaired.analysis_stats['reused'], repaired.analysis_stats['analyzed']), (2, 1))
        self.assertEqual(repaired.loader.process_file.call_args.args[0], damaged['info']['file_path'])

    def test_changed_unreadable_file_does_not_return_stale_results(self):
        self.warm_start()
        path = self.folder / 'photo.png'
        path.write_bytes(b'')
        warm = self.make_service()
        documents, failures = warm.analyze(self.folder)
        self.assertEqual((len(documents), len(failures)), (2, 1))
        self.assertNotIn(str(path), warm.file_ids)
        self.assertNotIn(str(path), warm.analysis_cache.load(self.folder))

    def test_different_folders_have_independent_snapshots(self):
        cold = self.warm_start()
        other = self.root / '다른 자료'
        other.mkdir()
        Image.new('RGB', (120, 120), 'green').save(other / 'photo.png')
        other_service = self.make_service()
        other_service.analyze(other)
        self.assertNotEqual(cold.analysis_cache.path_for(self.folder),
                            other_service.analysis_cache.path_for(other))
        warm = self.make_service()
        warm.analyze(self.folder)
        self.assertEqual(warm.analysis_stats['reused'], 3)
