# 담당 범위

> 2026-12-09 후속: [본문 FP32 CPU 최적화·동일 조건 실모델 비교](BODY_EMBEDDING_OPTIMIZATION_2026-12-09.md). 번역과 문서 내부 이미지 분석은 유지한다. 아래 이전 날짜의 측정은 당시 이력으로 보존한다.

> 최신 정정·재검증: [CONTROLLED_ANALYSIS_VALIDATION_2026-12-08.md](CONTROLLED_ANALYSIS_VALIDATION_2026-12-08.md). 624초/635초와 단회 30.9%만으로 속도 개선을 확정하지 않는다. 아래 과거 실측은 이력이며 현재 판단은 공통조건 반복 결과를 따른다.

2026-12-08 사용자 확인: `app.py`, `connection/service.py`, `gui/window.py`는 이수아 담당이다. 담당은 파일 전체의 단독 작성자와 다르며 기존 팀원 기여는 Git 이력으로 구분한다. 이번 수정의 상세 내용·이유·테스트는 [팀 공유 문서](TEAM_CHANGE_SUMMARY_2026-12-08.md)를 따른다.

| 담당자 | 파일·영역 | 현재 책임 |
|---|---|---|
| 이수아 | `app.py`, `connection/service.py`, `gui/window.py` | 모델 조립·공유, 분석/검색 연결, 증분 분석 연결, 파일/DB ID 연결, GUI 요청·진행·결과 표시 |
| 김하은 | `file_loader/document_loader.py`, 기존 `connection/translator.py` | 파일 수집·본문/내부 이미지 읽기, DeepL 번역 구현 |
| 윤소영 | `similarity/document_embedder.py`, `query_encoder/text_encoder.py` | 기존 청크 임베딩·검색어 번역/인코딩 구현 |
| 임현서 | `file_encoder/image_encoder.py`, `file_encoder/document_encoder.py` | 이미지와 문서 내부 이미지 인코딩 |
| 노민주 | `database/db_info.py`, `database/manager.py`, `database/document_faiss.py`, `database/image_faiss.py` | 파일 자료형·SQLite·본문/이미지 FAISS |
| 사용자 요청에 따른 AI 통합 코드 | `connection/analysis_cache.py`, `connection/text_preparation.py`, `connection/sentence_document_embedder.py`, `connection/onnx_body.py`, 연결 테스트·문서 | 폴더별 저장/복원, 모델 길이 분할, 별도 본문 모델 연결. 신규 캐시와 기존 어댑터를 구분. 후속 CPU ONNX 변환·실행은 AI 통합 코드 |

## 후속 final 최초 분석 최적화

사용자 요청으로 final 폴더와 같은 이름의 개인 브랜치에서 작업한다. 사용자 담당 connection/service.py에 분석 1회 내 동일 이미지 벡터 재사용을 추가했다. 픽셀·EXIF·인코더를 구분하고 파일·페이지·OCR 연결은 보존한다. 번역·팀원 로더/인코더/DB 구현은 수정하지 않았다. [파일별 변경·실제 모델 비교](FIRST_ANALYSIS_OPTIMIZATION_2026-12-08.md)를 참고한다.

## 현재 연결과 수정 경계

- app.py가 ko-sroberta(768차원)와 OpenCLIP(512차원)을 조립한다. 본문 검색어는 기존 임베더의 한→영 번역을 거치고, 이미지 검색어는 서비스가 기존 번역기를 거쳐 인코딩한다.
- 일반 사진과 문서 내부 그림은 공유 ImageEncoder를 사용하며 DocumentEncoder는 문서 그림을 전달한다. PDF/PPTX 본문은 로더가 별도로 추출한다.
- text_preparation.py는 본문과 OCR 텍스트를 모델 길이에 맞춰 나눈다(현재 유효 126토큰, 겹침 32). 파일명은 임베딩하지 않는다.
- GUI는 문서/이미지 두 모드다. 문서 검색은 PDF/PPTX의 본문·OCR·내부 이미지 최고 원본 점수, 이미지 검색은 이미지 파일의 시각 점수를 사용한다. 서비스·콘솔 통합검색은 전체 지원 파일의 본문/OCR/이미지 최고 점수와 내용 해시 중복 제거를 유지한다.
- 저장 결과가 같은 파일은 추출·모델 분석 없이 재사용한다. 매 실행 SQLite·메모리 FAISS는 현재 파일과 새 DB 번호로 구성한다. 기존 팀원 FAISS save/load를 앱에 연결한 방식이 아니다.
- 번역기·본문/이미지 엔진·로더·DB 구현은 이번 v4 수정에 포함하지 않았다. 사용자 담당 3개 파일과 신규 캐시·테스트·문서를 중심으로 변경했다.

## 원본 기여와 11월 통합 기록

아래는 과거 기여·수신 내역이다. 당시 표현을 현재 v4 동작이나 이번 변경 범위로 해석하지 않는다.

## 원본 기여 참고

아래 링크는 각 모듈의 원본 기여를 확인하는 자료입니다. 이후 수정 전부를 나타내거나 현재 파일과 동일함을 뜻하지 않습니다.

| 모듈 | 원본 기록 |
|---|---|
| 로더 | [김하은 · bdf874e](https://github.com/Edmond1889/local_file_search/blob/bdf874e/document_loader.py) |
| 이미지 검색어 인코더 | [duoloo · 5b08637](https://github.com/Edmond1889/local_file_search/blob/5b08637/text_encoder.py) |
| 본문 인코더 | [duoloo · 0b20d2d](https://github.com/Edmond1889/local_file_search/blob/0b20d2d/document_embedder.py) |
| 이미지·문서 이미지 인코더 | [hyunsli7557-ux · f86f7f8](https://github.com/Edmond1889/local_file_search/blob/f86f7f8/encoders/image_encoder.py), [b6dd0e8](https://github.com/Edmond1889/local_file_search/blob/b6dd0e8/encoders/document_encoder.py) |
| SQLite·FAISS | [nohminju · d3a7462](https://github.com/Edmond1889/local_file_search/blob/d3a7462/database/manager.py), [2a4d883](https://github.com/Edmond1889/local_file_search/blob/2a4d883/database/faiss.py) |

팀원 DocumentEmbedder가 청크 처리와 검색어 한→영 번역을 담당합니다. SentenceDocumentEmbedder는 모델 생성과 `_encode()`를 구현해 같은 검색어 처리 흐름에서 ko-sroberta를 사용합니다.

## 11월 통합 당시 코드의 책임 (이력)

- `app.py`는 모델·인덱스를 조립하고 이미지 경로에 한→영 번역기를 전달합니다.
- `connection/service.py`는 본문 검색어를 임베더에 전달하고 이미지 검색어는 번역 후 이미지 검색 인코더에 전달합니다.
- `connection/sentence_document_embedder.py`는 팀원 `encode_query()`를 상속합니다. 문서 본문은 추출한 원문으로 인코딩합니다.
- `database/faiss.py`는 두 팀원 인덱스에 추가·검색을 위임하고 기존 통합 저장 자료의 호환을 담당합니다.
- connection/text_preparation.py: 모델 길이를 넘는 추출 본문의 분할. 파일명·OCR은 처리하지 않음.

과거 팀원 코드 복원과 번역기 연결 과정은 [활동 기록](ACTIVITY_LOG.md)에 보존했습니다.


## 11월 main 수신 변경 (이력) — 3610720 → fc2a48d

| 담당·파일 | main에서 받은 변경 |
|---|---|
| 김하은 · connection/translator.py | Google을 DeepL 양방향 번역으로 교체. 한→영·영→한 함수, .env API 키 로딩, lru_cache 캐시, 단독 영단어가 그대로 반환될 때 관사를 붙여 재시도 추가 |
| 김하은 · connection/service.py | 본문용 영→한, 이미지용 한→영 번역 연결. 원본 유사도 최댓값 정렬은 유지 |
| 윤소영(duoloo) · similarity/document_embedder.py | 검색어 인코딩 전 한→영 번역과 모델 입력 길이 속성 추가 |
| 윤소영(duoloo) · gui/window.py | 원본 점수만 표시하던 결과 카드에 환산 일치도 %와 원본 유사도를 함께 표시 |
| 노민주 · database/faiss.py | 개별 검색의 min_score 인자 제거, 하한·RRF 방식의 search_combined 보조 함수 추가, 벡터 배열 차원 검사 보완 |
| 노민주 · database/manager.py | DB 처리 설명·주석 보강. 이번 차이에서 실행 동작 변경은 없음 |

FAISS save/load는 기존 기능입니다. GUI 환산식·DeepL 번역기·FAISS 알고리즘은 수신한 팀원 구현을 유지했습니다. 표의 작성자는 이번 Git 커밋 기준이며 파일 전체의 단독 작성자를 뜻하지 않습니다.

## 11월 로컬 통합 수정 (이력) — fc2a48d 대비

| 파일·영역 | 로컬 통합 시 수정 |
|---|---|
| similarity/document_embedder.py | 팀원 코드의 번역기 import를 실제 connection.translator 경로로 수정. 팀원 파일의 추가 수정은 이것뿐 |
| app.py | 이미지 검색에 한→영 번역기를 전달하고 본문 검색어는 팀원 임베더에 그대로 전달 |
| connection/service.py | 기존 미커밋 번역 작업과 main의 충돌 해결. 주입받은 함수를 경로별로 호출하고 예외·빈 값·잘못된 반환이면 원문 사용 |
| connection/sentence_document_embedder.py | 팀원 encode_query를 상속해 한국어 검색어를 영어로 번역하고 ko-sroberta로 인코딩 |
| requirements.txt·.gitignore | deepl·python-dotenv 의존성과 .env 제외 규칙 반영 |
| 테스트·비교 도구·문서 | 번역 방향·실패 대체·중복 번역 방지 검증, 변경된 FAISS API·GUI 표시 반영. 과거 Google 평가와 현재 DeepL 연결 구분 |

본문 모델과 분할·모델 공유 구조는 유지했습니다. [GUI 설치·실행](../README.md#4-gui-설치와-실행)
