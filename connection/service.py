"""로더·인코더·FAISS 검색 결과를 SQLite 파일 정보와 연결한다."""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from math import isfinite
from hashlib import sha256
from pathlib import Path
import numpy as np

from database.db_info import DocumentInfo
from file_loader.document_loader import DocumentScanner, DocumentChunk
from connection.analysis_cache import CachedDocument

# 팀원 스캐너의 지원 목록을 그대로 사용하고 검색 경로 분류만 서비스에서 담당한다.
IMAGE_EXTENSIONS = DocumentScanner.SUPPORTED_EXTENSIONS & {'.jpg', '.jpeg', '.png', '.webp'}
DOCUMENT_EXTENSIONS = DocumentScanner.SUPPORTED_EXTENSIONS & {'.pdf', '.pptx'}


class ScoredFile(tuple):
    """기존 (파일, 점수) 규격을 유지하며 본문/이미지 출처를 보존한다."""
    def __new__(cls, file, score, source):
        result = super().__new__(cls, (file, score))
        result.source = source
        return result


@dataclass(frozen=True)
class SearchResult:
    """score는 선택 근거의 원본 코사인 유사도다."""
    file: DocumentInfo
    score: float
    source: str
    document_score: float | None
    image_score: float | None

    def __iter__(self):
        # 기존 (파일 정보, 점수) 소비 코드는 유지하면서 모델별 상세값도 제공한다.
        return iter((self.file, self.score))


class DocumentSearch:
    def __init__(self, loader, image_encoder, document_encoder,
                 document_embedder, query_encoder, repository, vector_index,
                 *, text_preparer=None, ocr_extractor=None,
                 image_query_translator=None,
                 document_query_translator=None, analysis_cache=None):
        self.analysis_cache = analysis_cache
        self.analysis_stats = None
        self.image_query_translator = image_query_translator
        self.document_query_translator = document_query_translator
        self.text_preparer = text_preparer
        self.ocr_extractor = ocr_extractor
        self.loader = loader
        self.image_encoder = image_encoder
        self.document_encoder = document_encoder
        self.document_embedder = document_embedder
        self.query_encoder = query_encoder
        self.repository = repository
        self.vector_index = vector_index
        self.file_ids = {}  # 실제 파일 경로 → DB가 반환한 번호

    def analyze(self, folder_path, *, progress=None):
        """파일을 읽어 벡터를 인덱싱하고 파일 정보를 저장한다."""
        folder = Path(folder_path).expanduser().resolve()
        if not folder.is_dir():
            raise ValueError("존재하는 폴더를 선택하세요.")
        if self.file_ids:
            raise ValueError("재분석은 새 서비스로 시작하세요.")

        report = progress or (lambda message: None)
        report('분석할 파일 목록 확인 중')
        files = list(DocumentScanner(str(folder)).scan_files())
        cached = self.analysis_cache.load(folder) if self.analysis_cache is not None else {}
        if self.analysis_cache is not None and self.analysis_cache.last_warning:
            report(self.analysis_cache.last_warning)
        entries, failures = [], []
        reused, metadata_changed = 0, False
        dims = self.vector_index.dims
        text_chunks = []
        image_vectors = {}  # 이번 분석에서 같은 이미지의 벡터 공유. 원본 픽셀은 보관하지 않음
        for file_number, file_path in enumerate(files, 1):
            path = Path(file_path)
            prefix = f'[{file_number}/{len(files)}] {path.name}'
            report(f'{prefix}: 변경 여부 확인 중')
            try:
                stat = path.stat()
                file_hash = self._file_hash(path)
                cached_entry = cached.get(str(path))
                if cached_entry is not None and cached_entry.info.file_hash == file_hash:
                    info = replace(cached_entry.info, file_size=stat.st_size, file_id=None,
                                   updated_at=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat())
                    metadata_changed |= info != cached_entry.info
                    cached_entry.info = info
                    entries.append(cached_entry)
                    reused += 1
                    report(f'{prefix}: 저장된 분석 결과 재사용')
                    continue
                report(f'{prefix}: 본문·이미지 읽는 중')
                chunks = self.loader.process_file(str(path))
                if not chunks:
                    failures.append((path, "읽을 본문이나 이미지가 없습니다."))
                    continue
                info = DocumentInfo(
                    file_path=str(path),
                    file_name=path.name,
                    file_extension=path.suffix.lower(),
                    file_size=stat.st_size,
                    file_hash=file_hash,
                    created_at=(cached_entry.info.created_at if cached_entry is not None
                                else datetime.now(timezone.utc).isoformat()),
                    updated_at=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
                )
            except OSError as error:
                failures.append((path, str(error)))
                continue

            # 문서 이미지도 chunk_type이 image이므로 원본 확장자로 인코더를 고른다.
            encoder = (self.document_encoder if path.suffix.lower() in DOCUMENT_EXTENSIONS
                       else self.image_encoder)
            # 모델 오류는 읽기 실패로 숨기지 않고 호출자에게 전달한다.
            entry = CachedDocument(info, [], np.empty((0, dims['doc']), dtype=np.float32),
                                   [], np.empty((0, dims['img']), dtype=np.float32))
            file_texts = []
            file_images = [chunk for chunk in chunks if chunk.image is not None]
            if file_images:
                report(f'{prefix}: 이미지 {len(file_images)}개 분석 중')
                vectors = self._encode_images(encoder, file_images, image_vectors)
                entry.image_vectors = np.asarray(vectors, dtype=np.float32)
                # 검색 메타데이터에는 원본 픽셀이 필요 없다. 폴더 전체 이미지를 보관하지 않는다.
                entry.image_chunks = [replace(chunk, image=None) for chunk in file_images]

                # OCR을 선택한 경우 그림 속 글을 본문 청크로 추가
                if self.ocr_extractor is not None:
                    for image_number, chunk in enumerate(file_images, 1):
                        report(f'{prefix}: OCR {image_number}/{len(file_images)} 처리 중')
                        ocr_text = self.ocr_extractor.extract(chunk.image)

                        if ocr_text.strip():
                            file_texts.append(DocumentChunk(
                                file_name=chunk.file_name,
                                file_path=chunk.file_path,
                                page_number=chunk.page_number,
                                text=ocr_text,
                                chunk_type="ocr",
                                image=None
                            ))
                    del chunk  # OCR 반복문의 마지막 이미지 참조 해제
            file_texts.extend(chunk for chunk in chunks if chunk.text.strip())
            try:
                after = path.stat()
                if (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns) != (
                        after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                    failures.append((path, '분석 도중 파일이 변경됐습니다. 다시 분석하세요.'))
                    continue
            except OSError as error:
                failures.append((path, str(error)))
                continue
            text_chunks.extend(file_texts)
            entries.append(entry)
            del chunks, file_images

        if self.text_preparer is not None:
            report(f'본문 {len(text_chunks)}개를 검색 길이에 맞추는 중')
            text_chunks = self.text_preparer.prepare(text_chunks)

        if text_chunks:
            # 같은 본문은 한 번만 인코딩하되 각 파일·페이지의 메타데이터는 유지한다.
            unique_chunks, text_positions, by_text = [], [], {}
            for chunk in text_chunks:
                if chunk.text not in by_text:
                    by_text[chunk.text] = len(unique_chunks)
                    unique_chunks.append(chunk)
                text_positions.append(by_text[chunk.text])
            report(f'본문 {len(unique_chunks)}개 임베딩 중')
            self.document_embedder.embed_chunks(unique_chunks)
            vectors = self.document_embedder.embeddings[text_positions]
            by_path = {entry.info.file_path: entry for entry in entries}
            rows = {}
            for chunk, vector in zip(text_chunks, vectors):
                by_path[chunk.file_path].document_chunks.append(chunk)
                rows.setdefault(chunk.file_path, []).append(vector)
            for file_path, values in rows.items():
                by_path[file_path].document_vectors = np.asarray(values, dtype=np.float32)

        # 현재 폴더 순서로 캐시·새 결과를 함께 구성해 삭제 파일과 이전 DB 번호를 제외한다.
        document_entries = [entry for entry in entries if entry.document_chunks]
        if document_entries:
            self.vector_index.add_documents(
                np.concatenate([entry.document_vectors for entry in document_entries]),
                [chunk for entry in document_entries for chunk in entry.document_chunks])
        image_entries = [entry for entry in entries if entry.image_chunks]
        if image_entries:
            self.vector_index.add_images(
                np.concatenate([entry.image_vectors for entry in image_entries]),
                [chunk for entry in image_entries for chunk in entry.image_chunks])

        report('검색 인덱스·파일 정보 저장 중')
        documents = [entry.info for entry in entries]
        file_ids = {}
        for info in documents:
            file_ids[info.file_path] = self.repository.save(info)
        deleted = len(set(cached) - set(files))
        if self.analysis_cache is not None:
            dirty = (len(entries) != reused or deleted or failures or metadata_changed
                     or self.analysis_cache.last_warning or not self.analysis_cache.path_for(folder).exists())
            if dirty:
                report('다음 실행에 재사용할 분석 결과 저장 중')
                self.analysis_cache.save(folder, entries)
        self.file_ids = file_ids
        self.analysis_stats = dict(reused=reused, analyzed=len(entries) - reused,
                                   deleted=deleted, failed=len(failures),
                                   cache_enabled=self.analysis_cache is not None)
        report(f'분석 완료: 재사용 {reused}개 / 새로 분석 {len(entries) - reused}개 / 삭제 {deleted}개')
        return documents, failures

    @staticmethod
    def _encode_images(encoder, chunks, cache):
        """로더가 RGB로 정규화한 같은 픽셀·방향 정보를 한 번 분석하고 순서 복원."""
        keys, missing = [], {}
        for chunk in chunks:
            image = chunk.image
            digest = sha256(str((image.mode, image.size)).encode('ascii'))
            digest.update(image.getexif().tobytes())
            digest.update(image.tobytes())
            key = (id(encoder), digest.digest())
            keys.append(key)
            if key not in cache and key not in missing:
                missing[key] = image
        if missing:
            vectors = encoder.encode_batch(list(missing.values()))
            if len(vectors) != len(missing):
                raise ValueError("이미지 벡터 수와 청크 수가 일치하지 않습니다.")
            for key, vector in zip(missing, vectors):
                cache[key] = np.asarray(vector, dtype=np.float32).copy()
        return np.asarray([cache[key] for key in keys], dtype=np.float32)

    @staticmethod
    def _file_hash(path):
        digest = sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        return digest.hexdigest()

    def search(self, query, top_k=5, mode='hybrid'):
        """반환 파일 종류와 검색 근거를 분리한다. 문서는 본문·OCR·그림을 사용한다."""
        query = query.strip()
        if not query or top_k <= 0:
            return []

        if mode == 'hybrid':
            return self.search_hybrid(query, top_k=top_k)
        if mode == 'documents':
            matches = self._search_combined(query, top_k, DOCUMENT_EXTENSIONS,
                                            deduplicate_content=False)
            return [ScoredFile(match.file, match.score, match.source) for match in matches]
        if mode == 'images':
            return self._search_channel(query, top_k, 'images', IMAGE_EXTENSIONS)
        raise ValueError("검색 대상은 documents, images 또는 hybrid입니다.")

    def _search_channel(self, query, top_k, channel, allowed_extensions):
        """한 모델로 검색하되 허용된 파일의 최고 점수만 반환한다."""
        key = 'doc' if channel == 'documents' else 'img'
        metas = self.vector_index.chunk_metas[key]
        count = len(metas)
        if not count or not any(Path(meta.get('file_path', '')).suffix.lower()
                                in allowed_extensions for meta in metas):
            return []
        if channel == 'documents':
            doc_query = self._translate_query(query, self.document_query_translator)
            query_vector = self.document_embedder.encode_query(doc_query)
            hits = self.vector_index.search_documents(query_vector, top_k=count)
        else:
            image_query = self._translate_query(query, self.image_query_translator)
            query_vector = self.query_encoder.encode_text(image_query)
            hits = self.vector_index.search_images(query_vector, top_k=count)
        results = []
        seen = set()

        # FAISS가 점수순으로 반환하므로 같은 파일의 첫 결과가 최고 점수다.
        for hit in hits:
            if channel == 'documents' and hit['chunk'].get('chunk_type') == 'filename':
                continue  # 이전 인덱스의 파일명 청크도 검색에 사용하지 않는다.
            file_path = hit['chunk']['file_path']
            if Path(file_path).suffix.lower() not in allowed_extensions:
                continue
            file_id = self.file_ids[file_path]
            if file_id in seen:
                continue
            seen.add(file_id)
            info = self.repository.find_by_id(file_id)
            if info is None:
                raise LookupError(f"DB에 파일 번호 {file_id}가 없습니다.")
            result = ScoredFile(info, hit['score'], channel)
            results.append(result)
            if len(results) >= top_k:
                break
        return results

    @staticmethod
    def _translate_query(query, translator):
        if translator is not None:
            try:
                translated = translator(query)
                if isinstance(translated, str) and translated.strip():
                    return translated.strip()
            except Exception as error:
                print(f"[검색어 번역 오류] 원본 검색어를 사용합니다: {error}")
        return query

    def search_hybrid(self, query, top_k=5):
        """본문·OCR·이미지 검색 결과 중 높은 원본 유사도로 정렬한다."""
        return self._search_combined(query, top_k, DOCUMENT_EXTENSIONS | IMAGE_EXTENSIONS)

    def _search_combined(self, query, top_k, allowed_extensions, *, deduplicate_content=True):
        """파일 종류를 먼저 제한하고 두 모델의 최고 원본 점수로 파일을 정렬한다."""
        query = query.strip()
        if not query or top_k <= 0:
            return []

        # 최종 결과 수를 제한하기 전에 등록 파일 전체에서 최고 점수를 찾는다.
        count = max(len(self.file_ids), top_k)
        doc_hits = self._search_channel(query, count, 'documents', allowed_extensions)
        image_hits = self._search_channel(query, count, 'images', allowed_extensions)

        records = {}
        for mode, hits in (('documents', doc_hits), ('images', image_hits)):
            for info, raw in hits:
                extension = Path(info.file_path).suffix.lower()
                if extension not in allowed_extensions:
                    continue
                raw = float(raw)
                if not isfinite(raw):
                    continue
                record = records.setdefault(
                    info.file_id,
                    dict(file=info, documents=None, images=None)
                )
                previous = record[mode]
                if previous is None or raw > previous:
                    record[mode] = raw

        ranked_matches = []
        for record in records.values():
            available = [
                (record[mode], mode)
                for mode in ('documents', 'images')
                if record[mode] is not None
            ]
            raw_score, source = max(available, key=lambda item: item[0])
            result = SearchResult(
                record['file'], raw_score, source,
                record['documents'], record['images']
            )
            ranked_matches.append(result)

        # 원본 유사도 내림차순으로 정렬 (동점이면 파일 경로 순)
        ranked_matches.sort(
            key=lambda item: (-item.score,
                              item.file.file_path.casefold(),
                              item.file.file_path)
        )

        results, seen = [], set()
        for match in ranked_matches:
            file_hash = getattr(match.file, 'file_hash', None)
            # 개별 문서 검색은 기존처럼 파일별로 유지하고 통합검색만 내용 중복을 묶는다.
            identity = (('hash', file_hash) if deduplicate_content and file_hash
                        else ('path', match.file.file_path))
            if identity in seen:
                continue
            seen.add(identity)
            results.append(match)
            if len(results) >= top_k:
                break
        return results
