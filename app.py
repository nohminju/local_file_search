"""실제 팀원 로더·인코더·DB를 조립하여 실행한다."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import open_clip

from file_loader.document_loader import DocumentLoader
from file_encoder.image_encoder import ImageEncoder
from file_encoder.document_encoder import DocumentEncoder
from similarity.document_embedder import DocumentEmbedder
from query_encoder.text_encoder import KoreanTextEncoder
from database.manager import Repository
from database.faiss import FaissManager
from connection.service import DocumentSearch
from connection.text_preparation import DocumentTextPreparer
from file_encoder.ocr_extractor import OCRExtractor
from connection.translator import translate_ko_to_en
from connection.analysis_cache import AnalysisCache, build_cache_profile


def build_service(*, enable_ocr=False, progress=None, cache_dir=None):
    report = progress or (lambda message: None)
    report('이미지 검색 모델 준비 중 (첫 실행은 다운로드가 필요합니다)')
    model_name = 'xlm-roberta-base-ViT-B-32'
    pretrained = 'laion5b_s13b_b90k'
    image_encoder = ImageEncoder(model_name=model_name, pretrained=pretrained)
    document_encoder = DocumentEncoder(image_encoder=image_encoder)
    query_encoder = KoreanTextEncoder(
        model=image_encoder.model,
        tokenizer=open_clip.get_tokenizer(model_name),
    )
    document_embedder = DocumentEmbedder(model=image_encoder.model,
                                         tokenizer=query_encoder.tokenizer,
                                         progress=report)
    report('본문 검색 모델 준비 완료: OpenCLIP (이미지 모델 공유)')
    text_preparer = DocumentTextPreparer(query_encoder.tokenizer.tokenizer,
                                         document_embedder.max_seq_length)

    # CPU에서 오래 걸리는 OCR은 화면에서 선택한 경우에만 준비한다.
    ocr_extractor = None
    if enable_ocr:
        report('OCR 모델 준비 중 (첫 실행은 다운로드가 필요합니다)')
        ocr_extractor = OCRExtractor()

    from huggingface_hub.constants import HF_HUB_CACHE
    root = Path(__file__).resolve().parent
    model_directories = [Path(HF_HUB_CACHE) / name for name in (
        'models--laion--CLIP-ViT-B-32-xlm-roberta-base-laion5B-s13B-b90k',
        'models--xlm-roberta-base',
    )]
    if enable_ocr:
        storage = ocr_extractor.reader.model_storage_directory
        if isinstance(storage, (str, Path)):
            model_directories.append(Path(storage))
    max_length = document_embedder.max_seq_length
    settings = dict(image_model=model_name, image_weights=pretrained,
                    body_model=model_name, body_weights=pretrained,
                    body_backend='openclip-shared',
                    max_seq_length=max_length if isinstance(max_length, int) else None,
                    overlap=32, ocr=enable_ocr, ocr_languages=['ko', 'en'],
                    ocr_min_confidence=0.3, doc_dim=512, img_dim=512)
    analysis_cache = AnalysisCache(cache_dir if cache_dir is not None else root / '.analysis-cache',
                                   build_cache_profile(root, settings, model_directories),
                                   doc_dim=512, img_dim=512)

    session = TemporaryDirectory(prefix='document-search-')
    repository = Repository(str(Path(session.name) / 'document_metadata.db'))
    service = DocumentSearch(DocumentLoader(), image_encoder, document_encoder,
                             document_embedder, query_encoder, repository,
                             FaissManager(doc_dim=512, img_dim=512),
                             text_preparer=text_preparer,
                             ocr_extractor=ocr_extractor,
                             image_query_translator=translate_ko_to_en,
                             analysis_cache=analysis_cache)
    service.session_directory = session
    return service


def main():
    folder = input('분석할 폴더: ').strip().strip('"')
    if not Path(folder).is_dir():
        raise ValueError('존재하는 폴더를 입력하세요.')
    print('실제 모델 준비·분석 중입니다. 첫 실행은 모델 다운로드가 필요할 수 있습니다.')
    service = build_service(enable_ocr='--ocr' in sys.argv, progress=print)
    documents, failures = service.analyze(folder)
    print(f'저장 {len(documents)}개 / 읽기 실패 {len(failures)}개')
    for path, reason in failures:
        print(f'{path.name}: {reason}')
    while True:
        query = input('검색 문장 (Enter로 종료): ').strip()
        if not query:
            break
        results = service.search(query)
        for result in results:
            info, score = result
            source = {'documents': '본문', 'images': '이미지'}[result.source]
            print(f'{info.file_name} / {source} 원본 유사도 {score:.4f}\n{info.file_path}')
        if not results:
            print('해당 검색 대상의 결과가 없습니다.')


if __name__ == '__main__':
    if '--gui' in sys.argv:
        from gui.window import DocumentSearchApp
        DocumentSearchApp(build_service).mainloop()
    else:
        main()
