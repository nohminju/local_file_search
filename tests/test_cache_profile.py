"""설명 수정과 실제 분석 코드 변경의 캐시 구분 검증."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from connection.analysis_cache import _source_fingerprint, build_cache_profile


class CacheProfileTests(unittest.TestCase):
    def fingerprint(self, source):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'source.py'
            path.write_text(source, encoding='utf-8')
            return _source_fingerprint(path)

    def test_comments_and_formatting_preserve_fingerprint(self):
        self.assertEqual(self.fingerprint('value = 32\n'),
                         self.fingerprint('# 설정 설명\nvalue=32  # 겹침 길이\n'))

    def test_docstrings_preserve_fingerprint(self):
        original = '"""모듈 설명"""\nclass Model:\n    """모델 설명"""\n    def run(self):\n        """실행 설명"""\n        return 32\n'
        revised = 'class Model:\n    def run(self):\n        return 32\n'
        self.assertEqual(self.fingerprint(original), self.fingerprint(revised))

    def test_executable_change_invalidates_fingerprint(self):
        self.assertNotEqual(self.fingerprint('value = 32\n'),
                            self.fingerprint('value = 64\n'))

    def test_analysis_settings_invalidate_profile(self):
        root = Path(__file__).resolve().parents[1]
        self.assertNotEqual(build_cache_profile(root, {'ocr': False}),
                            build_cache_profile(root, {'ocr': True}))
