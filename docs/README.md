# 문서 안내

현재 기준: 2026-12-09, `document-search-demo-final`. 기존 파일·경로를 유지하면서 읽는 순서를 정리했다.

## 먼저 읽을 문서

| 순서 | 문서 | 용도 |
|---:|---|---|
| 1 | [프로젝트 README](../README.md) | 설치·실행·현재 기능·코드 실행 순서 |
| 2 | [분석·검색 동작](SEARCH_BEHAVIOR.md) | 모델 조립·변경 파일 판정·검색 정책 상세 |
| 3 | [이 문서](README.md) | 테스트 근거·담당·이전 기록 찾기 |

## 필요한 경우에만 읽기

| 문서 | 용도 |
|---|---|
| [담당 범위](CODE_OWNERSHIP.md) | 사용자 담당·팀원 기여·AI 통합 경계 |
| [Intel GPU 본문 검증](INTEL_GPU_BODY_2026-12-09.md) | 현재 GPU 변경의 파일별 이유·실측·한계·노션 요약 |
| [GUI 일치도·진행 표시](GUI_SCORE_PROGRESS_2026-12-09.md) | 문서 모드에만 적용한 수식·진행 검사 |
| [샘플 출처](../test_esset/incremental_real_20261208/README.md) | 공개 원본·생성 PDF/PPTX 구분 |
| [활동 기록](ACTIVITY_LOG.md) | 사용자 결정·AI 작업·검증·게시 상태의 누적 이력 |

현재 회귀는 154개 통과했다. GPU 비교는 같은 ko-sroberta FP32·전체 124개·OCR 꺼짐·각 두 번 조건이다. 이 PC에서 전체 중앙값 810.7→485.1초를 관측했으며 GPU 최초 준비 약 30.3초는 별도다. 다른 PC 속도·일반 검색 정확도를 보장하지 않는다. 상세 수치·JSON은 GPU 보고서에 연결했다.

## 이전 기록

아래 보고서의 “현재”, 테스트 개수, 미구현 목록은 작성 당시 기준이다. 현재 실행과 동작은 위 안내를 따른다.

<details>
<summary>이전 보고서 목록 펼치기</summary>

| 문서 | 기록의 의미 |
|---|---|
| [12/09 CPU ONNX 실험](BODY_EMBEDDING_OPTIMIZATION_2026-12-09.md) | 사용자 요청으로 되돌림. 현재 적용된 CPU 최적화가 아님 |
| [12/08 이미지 재사용 반복 비교](CONTROLLED_ANALYSIS_VALIDATION_2026-12-08.md) | 624초/635초·단회 해석 정정, 반복 인코딩 감소 검증 |
| [12/08 최초 단회 측정](FIRST_ANALYSIS_OPTIMIZATION_2026-12-08.md) | 반복 비교 이전 측정 이력 |
| [12/08 v4 팀 공유](TEAM_CHANGE_SUMMARY_2026-12-08.md) | 당시 파일별 변경·테스트·노션 초안 |
| [12/08 로딩 이슈](ISSUE_ANALYSIS_LOADING_2026-12-08.md) | 당시 원인 분석·적용/미구현 구분 |
| [12/08 변경 파일 검증](REAL_INCREMENTAL_VALIDATION_2026-12-08.md) | 실제 사진/PDF/PPTX 추가·교체·삭제 검사 |
| [11/25 main 비교](MAIN_COMPARISON_2026-11-25.md) | 이전 38파일·32질의. 현재 정확도 수치가 아님 |
| [11/20 통합 기록](INTEGRATION_NOTES_2026-11-20.md) | 당시 팀원 변경·통합 판단 |

</details>

## 문서 관리 기준

- 실행법·현재 기능은 루트 README, 상세 동작은 SEARCH_BEHAVIOR에 수정한다. 새 안내를 파일마다 덧붙이지 않는다.
- 실측 보고서는 재현 조건·결과·한계를 보존할 필요가 있을 때만 추가한다. 이전 수치를 현재 성능처럼 인용하지 않는다.
- 사용자 판단과 AI 검증은 ACTIVITY_LOG에 구분한다. 이전 활동 기록은 유지한다.
- `study/`, `docs/archive/`, `docs/records/`는 기존 Git 제외 로컬 자료다. 이번 파일 이동은 없다. 원시 로그의 로컬 경로는 원격 첨부가 아니다.
