"""폴더별 분석 결과를 원자적으로 저장한다. pickle과 FAISS 파일 경로 API는 쓰지 않는다."""
import ast
from dataclasses import asdict, dataclass
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

import numpy as np

from database.db_info import DocumentInfo
from file_loader.document_loader import DocumentChunk


@dataclass
class CachedDocument:
    info: DocumentInfo
    document_chunks: list
    document_vectors: np.ndarray
    image_chunks: list
    image_vectors: np.ndarray


def _source_fingerprint(path):
    """주석·서식·설명 문자열을 제외한 Python 구문 해시."""
    tree = ast.parse(Path(path).read_text(encoding='utf-8-sig'))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                del body[0]
    return sha256(ast.dump(tree, include_attributes=False).encode('utf-8')).hexdigest()


def build_cache_profile(root, settings, model_directories=()):
    """설정·분석 코드·패키지·캐시된 모델 파일 변경을 재사용 기준에 포함한다."""
    sources = [
        'app.py', 'connection/service.py', 'connection/analysis_cache.py',
        'connection/text_preparation.py', 'connection/sentence_document_embedder.py',
        'connection/onnx_body.py',
        'similarity/document_embedder.py', 'file_loader/document_loader.py',
        'file_encoder/image_encoder.py', 'file_encoder/document_encoder.py',
        'file_encoder/ocr_extractor.py',
    ]
    packages = {}
    for package in ('numpy', 'torch', 'open_clip_torch', 'sentence-transformers',
                    'transformers', 'pypdf', 'python-pptx', 'Pillow', 'easyocr',
                    'onnx', 'onnxruntime'):
        try:
            packages[package] = version(package)
        except PackageNotFoundError:
            packages[package] = None
    artifacts = []
    for directory in model_directories:
        directory = Path(directory)
        for path in sorted(directory.rglob('*')):
            if not path.is_file():
                continue
            relative = str(path.relative_to(directory))
            if 'refs' in path.parts:
                artifacts.append((directory.name, relative, sha256(path.read_bytes()).hexdigest()))
            elif path.suffix in {'.bin', '.safetensors', '.pth', '.pt', '.json', '.model', '.txt'}:
                stat = path.stat()
                artifacts.append((directory.name, relative, stat.st_size, stat.st_mtime_ns))
    payload = dict(schema=1, settings=settings, packages=packages, artifacts=artifacts,
                   sources={name: _source_fingerprint(Path(root) / name)
                            for name in sources})
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


class AnalysisCache:
    SCHEMA = 1

    def __init__(self, directory, profile, *, doc_dim=768, img_dim=512):
        self.directory = Path(directory)
        self.profile = profile
        self.dims = {'doc': doc_dim, 'img': img_dim}
        self.last_warning = None

    def path_for(self, folder):
        key = os.path.normcase(str(Path(folder).resolve()))
        return self.directory / (sha256(key.encode('utf-8')).hexdigest() + '.npz')

    @staticmethod
    def _chunk_data(chunk):
        return {name: getattr(chunk, name) for name in
                ('file_name', 'file_path', 'page_number', 'text', 'chunk_type')}

    def _validate(self, entry):
        if not isinstance(entry.info.file_path, str) or not isinstance(entry.info.file_hash, str):
            raise ValueError('잘못된 파일 메타데이터')
        for chunks, vectors, dim in (
            (entry.document_chunks, entry.document_vectors, self.dims['doc']),
            (entry.image_chunks, entry.image_vectors, self.dims['img']),
        ):
            if (vectors.dtype != np.float32 or vectors.shape != (len(chunks), dim)
                    or not np.isfinite(vectors).all()):
                raise ValueError('벡터 차원·개수·값이 올바르지 않습니다.')
            for chunk in chunks:
                if (chunk.file_path != entry.info.file_path or not isinstance(chunk.text, str)
                        or not isinstance(chunk.file_name, str)
                        or not isinstance(chunk.page_number, int) or chunk.image is not None):
                    raise ValueError('청크와 파일 정보가 일치하지 않습니다.')

    def load(self, folder):
        self.last_warning = None
        path = self.path_for(folder)
        if not path.exists():
            return {}
        try:
            with np.load(path, allow_pickle=False) as archive:
                meta = json.loads(archive['metadata'].tobytes().decode('utf-8'))
                if (meta['schema'] != self.SCHEMA or meta['profile'] != self.profile
                        or meta['folder'] != os.path.normcase(str(Path(folder).resolve()))):
                    self.last_warning = '모델·OCR·분석 설정이 달라 전체 재분석합니다.'
                    return {}
                entries = {}
                for row in meta['files']:
                    try:
                        entry = CachedDocument(
                            DocumentInfo(**row['info']),
                            [DocumentChunk(**chunk) for chunk in row['document_chunks']],
                            archive[row['document_key']].copy(),
                            [DocumentChunk(**chunk) for chunk in row['image_chunks']],
                            archive[row['image_key']].copy(),
                        )
                        self._validate(entry)
                        if entry.info.file_path in entries:
                            raise ValueError('중복 파일 경로')
                        entries[entry.info.file_path] = entry
                    except (KeyError, TypeError, ValueError, OSError, BadZipFile):
                        self.last_warning = '읽지 못한 저장 결과는 해당 파일을 다시 분석합니다.'
                return entries
        except (OSError, ValueError, KeyError, TypeError, UnicodeError, EOFError, BadZipFile):
            self.last_warning = '저장 결과를 읽지 못해 전체 재분석합니다.'
            return {}

    def save(self, folder, entries):
        arrays, rows = {}, []
        for number, entry in enumerate(entries):
            self._validate(entry)
            doc_key, image_key = f'doc_{number}', f'img_{number}'
            arrays[doc_key] = entry.document_vectors
            arrays[image_key] = entry.image_vectors
            info = asdict(entry.info)
            info['file_id'] = None  # 실행별 DB 번호는 재사용 대상에서 제외
            rows.append(dict(info=info, document_key=doc_key, image_key=image_key,
                             document_chunks=[self._chunk_data(c) for c in entry.document_chunks],
                             image_chunks=[self._chunk_data(c) for c in entry.image_chunks]))
        meta = dict(schema=self.SCHEMA, profile=self.profile,
                    folder=os.path.normcase(str(Path(folder).resolve())), files=rows)
        arrays['metadata'] = np.frombuffer(
            json.dumps(meta, ensure_ascii=False, allow_nan=False).encode('utf-8'), dtype=np.uint8)
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(dir=self.directory, prefix='analysis-', suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                np.savez_compressed(stream, **arrays)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path_for(folder))
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
