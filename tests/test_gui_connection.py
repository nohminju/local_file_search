"""창을 띄우지 않고 GUI의 작업 큐와 결과 처리를 검증한다."""
from types import SimpleNamespace
import queue
import unittest
from unittest.mock import Mock, patch
import torch

from connection.service import SearchResult, ScoredFile

from gui.window import DocumentSearchApp


class GuiConnectionTests(unittest.TestCase):
    def test_body_batch_progress_stops_before_search(self):
        class BodyModel(torch.nn.Module):
            def forward(self, values):
                return {'sentence_embedding': values}
        model = BodyModel()
        service = SimpleNamespace(document_embedder=SimpleNamespace(model=model, chunks=[1, 2, 3]))
        def analyze(folder, progress):
            model(torch.zeros((2, 2)))
            model(torch.zeros((1, 2)))
            return [1], []
        service.analyze = analyze
        app = self.make_app()
        app.service_factory.return_value = service
        self.assertEqual(app.analyze_job('documents'), (service, [1], []))
        messages = []
        while not app.messages.empty():
            messages.append(app.messages.get_nowait()[1])
        self.assertEqual(messages, ['본문 2/3개 분석 중', '본문 3/3개 분석 중'])
        self.assertFalse(model._forward_hooks)
        model(torch.ones((1, 2)))
        self.assertTrue(app.messages.empty())

    def test_failed_body_analysis_removes_progress_hook(self):
        class BodyModel(torch.nn.Module):
            def forward(self, values):
                return {'sentence_embedding': values}
        model = BodyModel()
        service = SimpleNamespace(document_embedder=SimpleNamespace(model=model, chunks=[1]))
        def analyze(folder, progress):
            model(torch.zeros((1, 2)))
            raise RuntimeError('failed')
        service.analyze = analyze
        app = self.make_app()
        app.service_factory.return_value = service
        with self.assertRaisesRegex(RuntimeError, 'failed'):
            app.analyze_job('documents')
        self.assertFalse(model._forward_hooks)

    def test_display_percent_clamps_without_changing_raw_score(self):
        for score, expected in ((-0.1, 0.), (0., 0.), (0.15, 15.), (0.235, 23.5), (0.32, 32.), (0.9, 90.), (1.01, 100.)):
            with self.subTest(score=score):
                self.assertEqual(DocumentSearchApp._format_percent(score), expected)

    def test_image_mode_keeps_previous_percent_scale(self):
        for score, expected in ((0.15, 0.), (0.235, 50.), (0.32, 100.), (0.9, 100.)):
            self.assertEqual(DocumentSearchApp._format_percent(score, 'images'), expected)

    def test_document_image_hit_uses_document_mode_percent(self):
        app = self.make_app()
        app.active_search_mode = 'documents'
        app.results_frame = Mock()
        app.clear_results = Mock()
        info = SimpleNamespace(file_name='visual.pdf', file_path='/visual.pdf')
        with patch('gui.window.ctk.CTkFrame'), patch('gui.window.ctk.CTkLabel') as label, \
             patch('gui.window.ctk.CTkButton'), patch('gui.window.ctk.CTkFont'):
            DocumentSearchApp.show_results(app, [ScoredFile(info, 0.32, 'images')])
        texts = [call.kwargs.get('text', '') for call in label.call_args_list]
        self.assertTrue(any('이미지 일치도 32.0% (원본 0.3200)' in text for text in texts))

    def make_app(self):
        app = object.__new__(DocumentSearchApp)
        app.folder = 'documents'
        app.active_search_mode = 'hybrid'
        app.busy = False
        app.analysis_started = None
        app.analysis_stage = ''
        app.service = None
        app.messages = queue.Queue()
        app.tasks = queue.Queue()
        for name in ('service_factory', 'status', 'folder_button', 'analyze_button',
                     'search_button', 'show_message', 'show_results', 'after',
                     'query_entry', 'mode_selector', 'ocr_option'):
            setattr(app, name, Mock())
        app.query_entry.get.return_value = '검색 문장'
        app.mode_selector.get.return_value = '문서 검색'
        app.ocr_option.get.return_value = 0
        return app

    def test_successful_analysis_keeps_same_service_for_search(self):
        app = self.make_app()
        service = Mock()
        service.analyze.return_value = ([], [])
        app.service_factory.return_value = service
        app.analyze()
        self.assertTrue(app.busy)
        self.assertIsNone(app.service)
        job, args = app.tasks.get_nowait()
        app.messages.put((job, job(*args), None))
        app.poll_messages()
        self.assertIs(app.service, service)
        self.assertFalse(app.busy)
        service.analyze.assert_called_once_with('documents', progress=app.report_progress)
        app.service_factory.assert_called_once_with(enable_ocr=False, progress=app.report_progress)
        app.search_button.configure.assert_called_with(state='normal')

    def test_failed_analysis_discards_previous_service(self):
        app = self.make_app()
        app.service = Mock()
        app.analyze()
        job, _ = app.tasks.get_nowait()
        app.messages.put((job, None, RuntimeError('model failed')))
        app.poll_messages()
        self.assertIsNone(app.service)
        self.assertFalse(app.busy)
        app.search_button.configure.assert_called_with(state='disabled')
        app.status.configure.assert_called_with(text='오류: model failed')

    def test_search_without_mode_displays_worker_results(self):
        app = self.make_app()
        app.service = Mock()
        app.service.search.return_value = []
        app.search()
        job, args = app.tasks.get_nowait()
        self.assertEqual(args, ('검색 문장', 'documents'))
        self.assertTrue(app.busy)
        app.messages.put((job, job(*args), None))
        app.poll_messages()
        app.service.search.assert_called_once_with('검색 문장', mode='documents')
        app.show_results.assert_called_once_with([])
        self.assertFalse(app.busy)

    def test_busy_state_blocks_duplicate_jobs(self):
        app = self.make_app()
        app.service = Mock()
        app.busy = True
        app.analyze()
        app.search()
        self.assertTrue(app.tasks.empty())

    def test_progress_keeps_analysis_busy_until_completion(self):
        app = self.make_app()
        app.analyze()
        app.report_progress('sample.pdf: OCR 1/2 처리 중')
        app.poll_messages()
        self.assertTrue(app.busy)
        self.assertIsNone(app.service)
        self.assertIn('sample.pdf: OCR 1/2', app.status.configure.call_args.kwargs['text'])

    def test_ocr_choice_is_captured_before_worker_runs(self):
        app = self.make_app()
        app.ocr_option.get.return_value = 1
        app.analyze()
        job, args = app.tasks.get_nowait()
        self.assertEqual(args, ('documents', True))
        app.ocr_option.configure.assert_called_with(state='disabled')

    def test_result_card_shows_original_score_and_source(self):
        app = self.make_app()
        app.results_frame = Mock()
        app.clear_results = Mock()
        app.active_search_mode = 'images'
        info = SimpleNamespace(file_name='cat.jpg', file_path='/cat.jpg')
        result = SearchResult(info, 0.260748, 'images', None, 0.260748)
        with patch('gui.window.ctk.CTkFrame'), patch('gui.window.ctk.CTkLabel') as label, \
             patch('gui.window.ctk.CTkButton'), patch('gui.window.ctk.CTkFont'):
            DocumentSearchApp.show_results(app, [result])
        texts = [call.kwargs.get('text', '') for call in label.call_args_list]
        self.assertTrue(any('이미지 일치도 65.1% (원본 0.2607)' in text for text in texts))
        self.assertFalse(any('0.0759' in text for text in texts))


    def test_individual_modes_are_captured_on_main_thread_and_passed_to_worker(self):
        for label, mode in [('이미지 검색', 'images'), ('문서 검색', 'documents')]:
            with self.subTest(mode=mode):
                app = self.make_app()
                app.service = Mock()
                app.service.search.return_value = []
                app.mode_selector.get.return_value = label
                app.search()
                job, args = app.tasks.get_nowait()
                self.assertEqual(args, ('검색 문장', mode))
                app.messages.put((job, job(*args), None))
                app.poll_messages()
                app.service.search.assert_called_once_with('검색 문장', mode=mode)
                self.assertIn('하한 미적용', app.status.configure.call_args.kwargs['text'])

    def test_filename_is_displayed_but_score_source_is_body(self):
        app = self.make_app()
        app.results_frame = Mock()
        app.clear_results = Mock()
        app.active_search_mode = 'documents'
        info = SimpleNamespace(file_name='persona.pptx', file_path='/persona.pptx')
        with patch('gui.window.ctk.CTkFrame'), patch('gui.window.ctk.CTkLabel') as label, \
             patch('gui.window.ctk.CTkButton'), patch('gui.window.ctk.CTkFont'):
            DocumentSearchApp.show_results(app, [ScoredFile(info, 0.9, 'documents')])
        texts = [call.kwargs.get('text', '') for call in label.call_args_list]
        self.assertIn('persona.pptx', texts)
        self.assertTrue(any('본문 일치도 90.0% (원본 0.9000)' in text for text in texts))
        self.assertFalse(any('파일명 유사도' in text or '재정렬' in text for text in texts))

    def test_busy_state_disables_mode_switch(self):
        app = self.make_app()
        app.set_busy(True)
        app.mode_selector.configure.assert_called_with(state='disabled')

    def test_analysis_summary_separates_reused_new_and_deleted_files(self):
        app = self.make_app()
        service = Mock()
        service.analysis_stats = dict(cache_enabled=True, reused=8, analyzed=2, deleted=1)
        app.messages.put((app.analyze_job, (service, [None] * 10, []), None))
        app.poll_messages()
        status = app.status.configure.call_args.kwargs['text']
        self.assertIn('재사용 8개', status)
        self.assertIn('새로 분석 2개', status)
        self.assertIn('삭제 1개', status)

    def test_document_mode_description_includes_document_images(self):
        app = self.make_app()
        app.clear_results = Mock()
        app.on_mode_change('문서 검색')
        text = app.status.configure.call_args.kwargs['text']
        self.assertIn('PDF·PPTX', text)
        self.assertIn('본문·이미지', text)
