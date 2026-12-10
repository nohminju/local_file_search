# Local File Search

선택한 폴더의 PDF·PPTX와 이미지 파일을 내용으로 검색하는 로컬 프로그램이다. 현재 기준은 2026-12-10, [document-search-demo-final 브랜치](https://github.com/Edmond1889/local_file_search/tree/document-search-demo-final)다.

처음에는 **이 README만 읽으면 된다.** 상세 구현은 [분석·검색 동작](docs/SEARCH_BEHAVIOR.md), 보고서·이전 기록은 [문서 안내](docs/README.md)에서 찾는다.

## 빠른 실행

현재 작업 PC에서는 PowerShell 터미널에 입력한다.

```powershell
Set-Location C:\Capstone\document-search-demo-final
& C:\Capstone\.venv314\Scripts\python.exe app.py --gui
```

**폴더 선택 → OCR 사용 여부 선택 → 분석 버튼 → 분석 완료 → 문서/이미지 검색 선택 → 검색어 입력 → 검색** 순서다. OCR은 기본 꺼짐이다. 코드·설정 변경 후에는 기존 창을 닫고 다시 실행한다.

<a id="4-gui-설치와-실행"></a>

## 다른 팀원 PC에서 설치

현재 브랜치의 프로젝트를 받은 뒤 `app.py`와 `requirements.txt`가 있는 폴더에서 실행한다. 명령은 소스 파일이 아니라 **PowerShell 터미널**에 입력한다.

```powershell
# 최초 한 번: 해당 PC의 가상환경과 라이브러리 준비
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 다음 실행부터는 아래 명령만 사용
& .\.venv\Scripts\python.exe app.py --gui
```

Python과 Tkinter가 필요하다. 검증 환경은 Windows·Python 3.14.3이며 다른 PC의 새 설치는 별도 확인이 필요하다. `py`가 없으면 정상 설치된 `python -m venv .venv`를 사용할 수 있다. 다른 사람의 `.venv`를 복사하지 않는다.

번역을 사용하려면 프로젝트 루트의 `.env`에 자신의 DeepL 키를 설정한다.

```dotenv
DEEPL_API_KEY=본인의_API_키
```

본문 검색어는 번역하지 않고 원문을 OpenCLIP 텍스트 인코더에 전달한다. 이미지 검색어만 **한→영 번역 → OpenCLIP 인코딩** 흐름을 사용하며 문서 내부 이미지 검색에도 적용한다. ASCII 검색어는 그대로, 키가 없거나 요청이 실패하면 원문을 사용한다. 이미지 검색어 번역에는 인터넷이 필요하며 해당 검색어가 DeepL로 전송된다. `.env`와 키는 공유·커밋하지 않는다.

## 현재 기능

| 항목 | 동작 |
|---|---|
| 문서 검색 | PDF/PPTX만 반환. 본문·선택한 OCR·문서 내부 이미지 검색 |
| 이미지 검색 | JPG/JPEG/PNG/WEBP만 반환. 이미지 내용 검색 |
| 변경된 파일만 분석 | 내용이 같은 파일은 저장 결과 재사용. 추가·변경 파일만 분석하고 삭제 반영 |
| 본문 모델 | OpenCLIP `xlm-roberta-base-ViT-B-32` / `laion5b_s13b_b90k`, 512차원 |
| 이미지 모델 | OpenCLIP `xlm-roberta-base-ViT-B-32` / `laion5b_s13b_b90k`, 512차원 |
| 모델 공유 | 본문·이미지·검색어가 같은 OpenCLIP 모델과 토크나이저 공유 |
| 진행 표시 | 처리 단계·경과 시간·본문 완료 개수·재사용/새 분석/삭제 수 |

본문은 8개씩 OpenCLIP으로 인코딩하며 이미지 실행 장치를 공유한다. 토크나이저 입력 상한 77토큰에 맞춰 본문을 분할하고 32토큰을 겹친다. 이전 ko-sroberta 본문용 Intel GPU 경로는 현재 앱에서 호출하지 않는다. 모델·본문 차원이 달라 기존 분석 캐시는 재사용하지 않으며 한 번 다시 분석한다.

GUI 일치도는 문서 모드에서 `원본×100`, 이미지 모드에서 기존 `(원본−0.15)/0.17×100`이며 둘 다 0~100%로 제한한다. 내부 이미지가 근거여도 문서 검색에는 문서 수식을 쓴다. 정확도·확률이 아니며 정렬에는 원본 유사도를 사용한다.

<a id="분석과-검색-흐름"></a>

## 코드 실행 순서

### 1. 앱 시작과 분석 요청

```text
app.py --gui
  → DocumentSearchApp(build_service): 화면·작업 큐 생성
  → 폴더 선택 후 분석 버튼
  → gui/window.py: analyze() → analyze_job()
  → app.py: build_service() → DocumentSearch.analyze()
```

화면을 띄울 때 모든 파일을 바로 분석하지 않는다. 분석 요청을 받으면 작업 스레드에서 모델을 준비한다. `build_service()`는 OpenCLIP 모델 → 같은 모델·토크나이저를 쓰는 본문/문서 이미지/검색어 인코더 → 본문 분할기 → 선택한 OCR → 캐시·SQLite·FAISS → 검색 서비스를 조립한다.

### 2. 폴더 분석

```mermaid
flowchart TD
    A[지원 파일 수집·저장 결과 읽기] --> B[파일 내용 해시 비교]
    B -->|같음| C[벡터·정보 재사용]
    B -->|새 파일·내용 변경| D[본문·이미지 추출]
    D --> E[이미지 분석·선택한 OCR]
    E --> F[새 본문 수집]
    F --> G[파일 순회 후 본문 분할·중복 제거·분석]
    C --> H[현재 파일의 인덱스·DB 구성]
    G --> H
    H --> I[필요하면 분석 결과 저장]
```

파일별 이미지 분석을 먼저 처리하고, 모은 새 본문은 파일 순회 후 묶어서 분석한다. 같은 본문·이미지는 한 분석 안에서 중복 계산을 줄이되 파일·페이지 연결을 유지한다. 삭제 파일은 새 인덱스에서 빠진다.

### 3. 검색과 화면 표시

```text
gui/window.py: search() → search_job()
  → connection/service.py: DocumentSearch.search(query, mode=...)
  → 본문 검색어는 원문 / 이미지 검색어는 한→영 번역
  → 검색어 벡터 → FAISS 검색
  → 파일 종류 필터·파일별 최고 점수·정렬
  → gui/window.py: poll_messages() → show_results()
```

문서 검색은 본문과 내부 이미지 양쪽, 이미지 검색은 이미지 채널만 조회한다. GUI는 큐로 진행·결과를 받아 화면을 갱신한다. 콘솔은 `app.py`를 `--gui` 없이 실행하며 모든 지원 파일의 통합검색을 사용한다. 콘솔 OCR은 `app.py --ocr`로 켠다.

## 코드와 저장 위치

| 경로 | 역할 |
|---|---|
| `app.py` | 진입점·모델/서비스 조립 |
| `gui/window.py` | 분석/검색 요청·작업 큐·화면 표시 |
| `connection/service.py` | 변경 파일 판정·분석 연결·검색 정책 |
| `file_loader/document_loader.py` | 수집·본문/내부 이미지 추출 |
| `connection/text_preparation.py` | 긴 본문 분할 |
| `similarity/document_embedder.py` | 공유 OpenCLIP 본문 인코딩·검색어 처리 |
| `connection/sentence_document_embedder.py`, `connection/intel_gpu_body.py` | 이전 ko-sroberta·Intel GPU 실험 코드 보존. 현재 앱에서는 미사용 |
| `file_encoder/`, `query_encoder/`, `similarity/` | 이미지·검색어·본문 인코딩 및 기존 번역 연결 |
| `database/`, `connection/analysis_cache.py` | SQLite·FAISS·분석 결과 저장/복원 |

분석 결과는 `.analysis-cache/`, 원본 모델은 Hugging Face 캐시를 사용한다. `.models/body-gpu/`는 이전 실험 자료이며 현재 앱에서 사용하지 않는다. SQLite는 실행별 임시 폴더, FAISS는 메모리에 구성한다. 원본 문서는 수정하지 않는다. 개인 환경과 캐시는 Git에서 제외한다.

모델·실행 장치·패키지·분석 코드·분할·OCR 설정이 바뀌면 다시 분석할 수 있다. 주석·서식·설명 문자열만 바뀌면 재사용한다. 재실행에도 모델 준비·파일 해시 확인·인덱스 복원 시간은 남는다.

## 검증과 제한

OpenCLIP 복원 후보에서 회귀 **157개가 통과**했다. 실제 모델에서 본문·이미지 모델과 토크나이저 공유, 본문/이미지 인덱스 및 캐시가 모두 512차원인 것을 확인했다. 대표 문서 6개·질의 8개에서 AI 최소 후보의 1위 포함은 한국어 8/8·영어 7/8이었다. 일부 자료 검증이며 전체 품질이나 수동 확정 정답률이 아니다. 본문 검색어 원문 사용을 유지하며 상세 조건은 [검색 동작](docs/SEARCH_BEHAVIOR.md)을 따른다. 이전 ko-sroberta 기준의 10/50→41/50과 GPU 속도 수치는 현재 OpenCLIP의 성능 수치가 아니다.

프로젝트 루트에서 회귀를 실행한다. 현재 작업 PC에서는 아래 `.venv` 대신 위 `.venv314` Python을 사용한다.

```powershell
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

첫 실행에는 OpenCLIP 모델 다운로드와 준비 시간이 든다. PDF/PPTX의 추출 가능한 본문과 삽입 이미지를 사용하며 페이지 전체 렌더링은 하지 않는다. PPT·HWP/HWPX·DOCX·TXT/MD는 수집하지 않는다. 파일명은 표시·열기에만 사용한다. 본문·이미지 점수는 정답 확률로 보정된 값이 아니다.

전체 OCR 켜짐 시간, 모든 질의의 정답률, 다른 PC 새 설치, 장시간 GUI 육안 검사는 미확인이다. 현재 CPU ONNX 경로는 사용하지 않는다.

<details>
<summary>실행 문제 확인</summary>

| 증상 | 확인 |
|---|---|
| app.py를 찾지 못함 | 프로젝트 루트에서 실행 |
| ModuleNotFoundError | 실행에 쓰는 같은 Python으로 requirements 설치 |
| Python만 출력되고 종료 | Windows 실행 별칭 대신 가상환경 Python 경로 지정 |
| Tk 오류 | Python 설치의 Tkinter/Tk 확인 |
| 출력 없이 대기 | 초기 라이브러리·모델 준비 구간 확인. 오류는 터미널 확인 |
| 번역 설정 수정 후 같은 결과 | 실패 결과가 번역 캐시에 남을 수 있어 앱 재시작 |
| FAISS 저장 테스트의 한글 임시 경로 오류 | 영문 임시 폴더에 TEMP·TMP를 지정하고 재실행 |

</details>
