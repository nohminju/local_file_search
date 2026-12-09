# Local File Search

2026-12-09 최신: [같은 ko-sroberta의 Intel GPU 본문 분석·실측](docs/INTEL_GPU_BODY_2026-12-09.md). 모델·FP32·번역·문서 내부 이미지 분석 유지. 이 PC에서 전체 분석 중앙값 810.7→485.1초, GPU 최초 준비 30.3초 별도. Intel GPU 미지원/준비 실패 시 기존 PyTorch로 실행한다. 회귀 154개·파일 변경 6단계를 확인했다. 아래 과거 날짜의 CPU 수치는 당시 기록이다.

PDF·PPTX의 추출 본문과 내부 이미지, 일반 이미지를 검색합니다. 현재 작업 폴더와 개인 GitHub 브랜치는 `document-search-demo-final`입니다. 기준본 `1700f69` 이후 최초 분석 최적화를 적용했습니다. [파일별 변경·이유·검증·노션 요약](docs/TEAM_CHANGE_SUMMARY_2026-12-08.md)을 먼저 참고하세요. Git 반영 상태와 후속 작업은 [활동 기록](docs/ACTIVITY_LOG.md)을 참고하세요.

## 1. main에서 받은 팀원 변경

아래 표는 11월 v3 통합 이력입니다. 현재 v4 변경은 위 팀 공유 문서와 3번 절을 따릅니다.

| 담당·파일 | main에서 받은 변경 |
|---|---|
| 김하은 · connection/translator.py | Google을 DeepL 양방향 번역으로 교체. 한→영·영→한 함수, .env API 키 로딩, lru_cache 캐시, 단독 영단어가 그대로 반환될 때 관사를 붙여 재시도 추가 |
| 김하은 · connection/service.py | 본문용 영→한, 이미지용 한→영 번역 연결. 원본 유사도 최댓값 정렬은 유지 |
| 윤소영(duoloo) · similarity/document_embedder.py | 검색어 인코딩 전 한→영 번역과 모델 입력 길이 속성 추가 |
| 윤소영(duoloo) · gui/window.py | 원본 점수만 표시하던 결과 카드에 환산 일치도 %와 원본 유사도를 함께 표시 |
| 노민주 · database/faiss.py | 개별 검색의 min_score 인자 제거, 하한·RRF 방식의 search_combined 보조 함수 추가, 벡터 배열 차원 검사 보완 |
| 노민주 · database/manager.py | DB 처리 설명·주석 보강. 이번 차이에서 실행 동작 변경은 없음 |

FAISS 저장·복원은 원래 있던 기능입니다. 이번 변경 전체를 신규 기능으로 설명하지 않습니다. GUI 환산식과 DeepL 번역기·FAISS 알고리즘은 팀원 변경을 그대로 수용했습니다.

`document-demo-v3`에서 추가로 받은 변경은 FAISS 분리입니다. 팀원은 문서용 `DocumentFaiss`와 이미지용 `ImageFaiss`에 벡터 추가·검색·저장·복원을 나눴습니다. 로컬의 `database/faiss.py`는 기존 호출부가 이 두 클래스로 인덱싱·검색하도록 연결하고 이전 통합 저장 형식도 읽습니다.

## 2. 로컬 통합 시 수정한 것

| 파일·영역 | 로컬 통합 시 수정 |
|---|---|
| similarity/document_embedder.py | 팀원 코드의 번역기 import를 실제 connection.translator 경로로 수정. 팀원 파일의 추가 수정은 이것뿐 |
| app.py | 이미지 검색에 한→영 번역기를 전달하고 본문 검색어는 팀원 임베더에 그대로 전달 |
| connection/service.py | 기존 미커밋 번역 작업과 main의 충돌 해결. 주입받은 함수를 경로별로 호출하고 예외·빈 값·잘못된 반환이면 원문 사용 |
| connection/sentence_document_embedder.py | 팀원 encode_query를 상속해 한국어 검색어를 영어로 번역하고 ko-sroberta로 인코딩 |
| requirements.txt·.gitignore | deepl·python-dotenv 의존성과 .env 제외 규칙 반영 |
| 테스트·비교 도구·문서 | 번역 방향·실패 대체·중복 번역 방지 검증, 변경된 FAISS API·GUI 표시 반영. 과거 Google 평가와 현재 DeepL 연결 구분 |

**본문 번역을 바로잡은 이유**

팀원 코드에서 한국어 검색어를 영어로 바꾸는 동작은 의도한 동작이었습니다. 다만 당시 main에 영어를 입력하면 서비스의 영→한과 임베더의 한→영이 연달아 실행됐습니다. 초기 통합에서는 AI가 한국어 검색어를 보존해야 한다고 잘못 판단해 임베더의 번역을 막았습니다. 이 판단은 Git 병합 충돌 해결과 별개였습니다. 현재는 서비스가 본문 검색어를 그대로 넘기고 팀원 임베더가 처리해, `고양이`는 영어로 한 번 번역하고 `cat`은 그대로 인코딩합니다.

기존 본문 어댑터·긴 본문 분할·이미지 모델 공유는 이번에 새로 만든 기능이 아니라 유지한 연결 구조입니다. 이후 실행 오류 점검에서는 app.py 첫 줄에 들어가 있던 터미널 명령 `python app.py --gui`만 제거했고 구문 검사와 앱 import가 통과했습니다. 팀원 GUI 계산식은 추가 수정하지 않았습니다.

기존 미커밋 작업은 stash 백업으로 보존했습니다. 당시 통합 수정과 비교 보고서는 사용자 저장소의 document-demo-v3 브랜치에서 관리했습니다. 원본 방식은 별도 compare 브랜치에서 비교할 수 있습니다. **GitHub main만 내려받으면 이 브랜치의 변경이 포함되지 않습니다.** 현재 코드는 개인 GitHub의 [document-search-demo-final 브랜치](https://github.com/Edmond1889/local_file_search/tree/document-search-demo-final)를 받으면 됩니다. 위 표는 11월 통합 이력이며 최신 성능 검증은 아래 별도 안내를 따릅니다. 다른 PC에는 가상환경을 복사하지 말고 아래 절차로 새로 만드세요.

<a id="분석과-검색-흐름"></a>

## 3. 현재 검색 진행 방식

### 폴더 분석

1. 선택 폴더와 하위 폴더에서 PDF·PPTX·JPG/JPEG/PNG/WEBP를 수집합니다.
2. 파일 전체 내용 해시와 저장 결과를 비교합니다. 같은 파일은 벡터·메타데이터를 재사용하고, 새 파일·변경 파일만 PDF/PPTX 본문·내부 이미지 또는 일반 이미지를 읽습니다. 삭제 파일은 제외합니다.
3. 새로 읽은 긴 본문은 현재 모델 기준 126토큰·32토큰 겹침으로 나눕니다. 같은 본문은 한 번 인코딩하고 파일·페이지 연결은 유지합니다.
4. 본문은 ko-sroberta 768차원, 이미지는 OpenCLIP 512차원으로 벡터화합니다.
5. 본문·이미지 벡터는 별도 FAISS 인덱스에, 파일 정보는 임시 SQLite DB에 보관합니다.

| 대상 | 모델 |
|---|---|
| 본문·본문 검색어 | jhgan/ko-sroberta-multitask |
| 이미지·이미지 검색어 | OpenCLIP xlm-roberta-base-ViT-B-32 / laion5b_s13b_b90k |

이미지와 이미지 검색어는 모델 객체를 공유하고 본문 모델은 별도로 로딩합니다.

### 검색어 처리와 결과 정렬

| 모드 | 진행 |
|---|---|
| 문서 검색 | 기존 한→영 번역 유지 → PDF/PPTX의 본문·선택한 OCR은 ko-sroberta, 내부 이미지는 OpenCLIP으로 검색 → 파일별 최고 원본 점수로 정렬하고 PDF/PPTX만 반환 |
| 이미지 검색 | 기존 한→영 번역 유지 → OpenCLIP으로 검색 → JPG/JPEG/PNG/WEBP 이미지 파일만 반환 |
| 통합검색(서비스·콘솔) | 두 인덱스의 모든 지원 파일을 검색 → 본문·OCR·이미지 최고 원본 점수 중 큰 값 선택 |

예를 들어 본문·이미지 검색 모두 `고양이`를 입력하면 한→영 번역 결과를 사용하고, `cat`은 API 호출 없이 그대로 사용합니다. 파일에서 추출한 본문은 원문으로 인덱싱합니다. 번역기는 ASCII 여부로 분기하며 실패 시 원문을 사용합니다. 개별 검색은 파일별 최고 점수를 사용합니다. 통합검색은 내용 해시로 중복을 묶고 동점은 경로순이며 기본 5개를 표시합니다.

앱은 원본 점수로 정렬합니다. 파일명은 결과 표시·열기·DB 연결에 사용합니다. 분석 결과는 앱 폴더의 `.analysis-cache/`에 폴더별로 저장합니다. 다음 실행에는 파일 내용 해시가 같은 결과를 재사용하고 새 파일·변경 파일만 다시 분석합니다. 삭제한 파일은 검색 결과와 해당 폴더의 저장 결과에서 제외합니다.

최초 분석은 모든 문서를 처리합니다. 재실행에도 모델 준비·파일 해시 확인·검색 인덱스 복원 시간은 남지만, 변경 없는 파일의 본문 추출·OCR·OpenCLIP 이미지 분석·본문 임베딩은 실행하지 않습니다. PDF/PPTX 내부 이미지 분석과 기존 번역 흐름은 유지합니다. 모델·패키지·분석 코드의 실행 구문·본문 분할·OCR 설정 또는 저장된 모델 파일이 바뀌면 해당 폴더를 다시 분석합니다. 주석·서식·docstring만 수정하면 재사용하며, 실행 코드 변경은 보수적으로 판정합니다. 이번 캐시 판정 방식 변경 직후에는 한 번 전체 재분석합니다. 캐시는 Git에서 제외합니다.

### GUI 일치도와 제약

GUI의 일치도 % 구성은 유지하며, 2026-12-09 사용자 요청으로 아래 환산식을 사용합니다.

```text
문서 검색 표시값 = 원본 점수 × 100 (0~100%로 제한)
이미지 검색 표시값 = (원본 점수 - 0.15) / (0.32 - 0.15) × 100 (기존 유지)
```

**문서 검색에서는 0.32는 32%, 0.90은 90%로 표시하며 이미지 검색은 기존 수치를 유지합니다. 정확도·확률이 아니며 정렬에는 원본 점수를 사용합니다.** 두 모델의 원본 점수도 같은 신뢰도로 보정된 값이 아니므로 통합 순위에 무관한 파일이 섞일 수 있습니다.

OCR은 GUI에서 선택한 경우 실행하며 기본값은 꺼짐입니다. 문서 내부 그림은 OCR 꺼짐 상태에서도 OpenCLIP으로 문서 검색에 활용합니다. 페이지 전체 이미지화와 PPT·HWP/HWPX·DOCX·TXT/MD 수집은 지원하지 않습니다. 저장된 분석 결과가 손상되면 해당 파일 또는 폴더를 다시 분석합니다. 번역 실패 후 원문 반환도 번역 함수의 캐시에 남을 수 있어 설정·네트워크를 고친 뒤 재시작이 필요할 수 있습니다.

## 4. GUI 설치와 실행

### 다른 사람의 Windows PC — 최초 한 번 준비

아래 명령은 **VS Code의 터미널 → 새 터미널 → PowerShell**에서 실행합니다. app.py 파일 안에 입력하지 마세요.

1. Python과 Tkinter, Python 실행 명령을 준비합니다. 기존 통합 검증은 Python 3.14에서 했습니다. 새 PC 전체 설치 검증은 아직 하지 않았습니다.
2. 현재 수정본이 포함된 프로젝트 폴더를 전달받고 VS Code에서 그 폴더를 엽니다. app.py와 requirements.txt가 보이는 위치가 프로젝트 루트입니다. 개인 .env와 다른 사람의 .venv는 공유하지 않습니다.
3. 터미널에서 현재 위치를 확인하고 가상환경·의존성을 준비합니다.

```powershell
# app.py와 requirements.txt가 나오는 위치인지 확인
Get-Location
Get-ChildItem app.py, requirements.txt

# 최초 한 번: 이 PC 전용 가상환경 생성과 라이브러리 설치
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

# GUI 실행
& .\.venv\Scripts\python.exe app.py --gui
```

`py`가 없지만 정상 설치된 `python` 명령이 있다면 첫 명령은 `python -m venv .venv`로 바꿀 수 있습니다. 둘 다 없다면 Python 설치·실행 경로 설정이 필요합니다. 가상환경 활성화 명령 없이 해당 Python을 직접 실행하므로 PowerShell 활성화 스크립트 정책을 바꿀 필요는 없습니다.

### 다음 실행부터

프로젝트 폴더를 열고 터미널에서 아래 명령만 실행합니다.

```powershell
& .\.venv\Scripts\python.exe app.py --gui
```

VS Code의 `Python: Select Interpreter`에서도 이 프로젝트의 `.venv\Scripts\python.exe`를 선택하면 편합니다. `python app.py --gui`는 터미널의 python이 이 환경을 가리킬 때 같은 방식으로 동작합니다. 처음에는 위처럼 경로를 명시하면 환경 혼동을 줄일 수 있습니다.

### DeepL 번역 설정

번역을 쓰려면 프로젝트 루트에 `.env` 파일을 만들고 자신의 API 키를 입력하거나 같은 이름의 환경 변수를 설정합니다.

```dotenv
DEEPL_API_KEY=본인의_API_키
```

키가 없거나 요청에 실패해도 원문 검색으로 대체합니다. 실제 번역 요청은 검색어를 외부 DeepL로 전송하므로 인터넷과 API 사용 가능 상태가 필요합니다. 실제 키는 Git에 포함하지 않습니다.

### 현재 작업 PC의 기존 환경으로 실행

아래 경로는 이 PC에만 해당합니다. 다른 사람은 위 절차로 자신의 .venv를 만드세요.

```powershell
Set-Location C:\Capstone\document-search-demo-final
& C:\Capstone\.venv314\Scripts\python.exe app.py --gui
```

창에서 **폴더 선택 → 분석 완료 → 검색어 입력 → 검색** 순서로 사용합니다. 문서 검색·이미지 검색을 선택할 수 있습니다. GUI가 뜨기 전 라이브러리를 불러오며 출력 없이 기다리는 구간이 있을 수 있습니다. 이전 11월 이 PC의 앱 import 확인은 약 16초였으며 다른 PC의 소요 시간을 보장하는 수치는 아닙니다. 첫 분석에는 모델 다운로드와 파일 분석 시간이 추가될 수 있습니다. Intel GPU를 사용할 수 있으면 같은 본문 모델의 FP32 계산에 사용하며 처음에는 GPU 그래프 준비 시간이 추가됩니다. 터미널에 실제 본문 장치가 표시됩니다. 장치/코드 변경 직후에는 기존 파일 캐시를 한 번 다시 만들고 다음부터 변경된 파일만 분석합니다. 코드 변경 전 창은 닫고 다시 실행하세요.

### 실행이 안 될 때

| 증상 | 확인할 부분 |
|---|---|
| python 실행 후 Python만 출력되고 종료 | 이 PC에서 확인한 Windows 실행 별칭 증상. 실제 .venv Python 경로를 지정해 실행 |
| app.py를 찾을 수 없음 | 터미널 위치를 app.py가 있는 프로젝트 폴더로 변경 |
| ModuleNotFoundError | 실행에 쓰는 같은 .venv Python으로 requirements.txt 설치 |
| tkinter 모듈·Tk 초기화 오류 | 설치한 Python에 Tkinter/Tk가 있는지 확인. pip requirements만으로 해결되는 항목이 아님 |
| 첫 줄의 python app.py --gui에서 SyntaxError | 실행 명령이 소스에 들어갔는지 확인. 명령은 터미널에 입력 |
| 출력 없이 기다림 | 라이브러리 초기 로딩 중인지 확인. 오류가 나오면 터미널 내용 확인 |

콘솔 실행은 같은 Python으로 `app.py`만 실행하면 됩니다.

## 검증과 추가 문서

**최신 재검증:** 이전 624초/635초 및 단회 30.9% 해석을 정정했습니다. 같은 모델 객체·조건의 A-B-B-A 4회 결과와 이미지 재사용 품질은 [반복 검증 보고서](docs/CONTROLLED_ANALYSIS_VALIDATION_2026-12-08.md)를 먼저 참고하세요. 아래 단회 시간은 당시 기록입니다.

최초 분석 최적화 후 회귀 **146개 통과**. 같은 전체 124개를 비어 있는 캐시로 비교해 분석 919.720초 → 635.759초를 관측했습니다. 같은 이미지의 반복 인코딩만 줄였으며 번역·문서 내부 이미지 분석은 유지했습니다. 모델 준비 제외·CPU·OCR 꺼짐·각 1회 측정입니다. [당시 단회 측정 기록·해석 정정](docs/FIRST_ANALYSIS_OPTIMIZATION_2026-12-08.md)을 먼저 참고하세요. 아래 140개/624.344초 등의 값은 앞선 v4 검증 이력입니다.

[원본 main과 통합본의 실제 검색 비교](docs/MAIN_COMPARISON_2026-11-25.md)에서 코드 차이·전체 질의 순위·원본 점수를 확인할 수 있습니다. 원본 방식 직접 실행은 [compare 브랜치](https://github.com/nohminju/local_file_search/tree/compare)의 안내를 참고하세요.

2026-12-08 코드 정리 후 회귀 테스트 **140개 통과**(15.748초). 실제 모델로 사진·PDF·PPTX 추가/교체/삭제 및 새 프로세스 재사용을 확인했습니다. 앞선 전체 113개 분석은 최초 저장 682.936초·재사용 2.199초, 새 샘플 추가 후 전체 124개 재사용은 2.269초였습니다(모델 준비 제외, CPU, OCR 꺼짐, 각 단일 실행). [현재 검증과 한계](docs/TEAM_CHANGE_SUMMARY_2026-12-08.md), [실제 파일 상세 검사](docs/REAL_INCREMENTAL_VALIDATION_2026-12-08.md), [로딩 이슈·개선안](docs/ISSUE_ANALYSIS_LOADING_2026-12-08.md). 이번 정리 후 전체 124개도 최초 624.344초·재사용 2.183초에 실패 없이 완료했고, 두 실행의 벡터·메타데이터·확인 검색 결과가 같았습니다. 이전 실행과의 미세 수치 차이 및 정리 후 실제 파일 6단계 재검사는 팀 공유 문서에 구분했습니다. 과거 38파일·32질의 번역 비교는 당시 버전의 실험이며 이번 v4 정확도 평가가 아닙니다.

가상환경을 준비한 PC에서 회귀 테스트는 다음과 같습니다.

```powershell
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

Windows FAISS 저장/복원 테스트에서 한글 사용자 임시 경로를 열지 못한 오류를 확인했고 영문 임시 경로에서는 통과했습니다. 앱의 분석 결과 저장은 NumPy 파일 스트림으로 처리하며, 복원한 벡터로 메모리 FAISS 인덱스를 구성합니다. 기존 FAISS 파일 저장/복원 API의 테스트가 같은 경로 오류로 실패하면 영문 경로의 임시 폴더를 지정할 수 있습니다. 아래 환경 변수는 현재 터미널 프로세스에 적용됩니다.

```powershell
# 프로젝트를 둔 전체 경로에 한글이 없는 경우의 예
New-Item -ItemType Directory -Force .integration-tmp\test-temp | Out-Null
$env:TEMP = (Resolve-Path .integration-tmp\test-temp).Path
$env:TMP = $env:TEMP
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

[담당·변경 구분](docs/CODE_OWNERSHIP.md), [검색 동작·과설계 점검·개선 후보](docs/SEARCH_BEHAVIOR.md), [문서 안내](docs/README.md), [활동 기록](docs/ACTIVITY_LOG.md)을 참고하세요. study/·docs/archive/·docs/records/는 로컬 보관 자료로 Git에서 제외하며 test_esset/은 제외하지 않습니다. 파일 이동·이름 변경은 없습니다.

2026-12-09 GUI 후속: [일치도 환산·본문 진행 표시](docs/GUI_SCORE_PROGRESS_2026-12-09.md). 본문 완료 개수를 표시하며, 이 표시 변경을 계산 속도 개선으로 설명하지 않습니다.
