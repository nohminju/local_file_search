# 문서 안내

현재 기준: 2026-12-08, `document-search-demo-v4` HEAD `9cb7df9`와 로컬 통합 변경. 최신 코드·테스트 설명과 과거 측정 기록을 구분한다.

| 문서 | 용도 |
|---|---|
| [팀 공유 변경 요약](TEAM_CHANGE_SUMMARY_2026-12-08.md) | 파일별 변경·이유·담당·테스트·과설계 점검·노션 붙여넣기 요약 |
| [프로젝트 실행 안내](../README.md) | Windows 설치·v4 실행 경로·DeepL 설정·현재 검증 명령 |
| [현재 검색 동작](SEARCH_BEHAVIOR.md) | 검색 대상과 근거, 번역·OCR·증분 분석, 과거 실험과 구분 |
| [로딩 이슈와 개선안](ISSUE_ANALYSIS_LOADING_2026-12-08.md) | 원인 우선순위·ko-sroberta 병목·적용 완료/미구현 구분 |
| [실제 증분 분석 검증](REAL_INCREMENTAL_VALIDATION_2026-12-08.md) | 실제 모델로 추가·교체·삭제·검색 갱신·참조 분석 대조 |
| [검증 샘플 안내](../test_esset/incremental_real_20261208/README.md) | 사진/PDF/PPTX 출처·다운로드 원본과 생성 문서 구분 |
| [담당 범위](CODE_OWNERSHIP.md) | 사용자 담당 3개 파일·팀원 엔진·통합 코드 책임 |
| [활동 기록](ACTIVITY_LOG.md) | 사용자 판단·AI 작업·실행 결과·남은 일의 누적 기록 |
| [11월 main·통합본 비교](MAIN_COMPARISON_2026-11-25.md) | 과거 38파일·32질의 점수. 현재 v4 정확도 수치 아님 |
| [11월 통합 기록](INTEGRATION_NOTES_2026-11-20.md) | 당시 팀원 변경·통합 판단. 현재 구현 안내 아님 |

## 현재 검증과 과거 실험

코드 정리 후 전체 회귀 140개 통과. 실제 모델 실행은 CPU·OCR 꺼짐이며, DeepL 키가 없어 영어 질의로 캐시와 검색 갱신을 검증했다. 기존 번역 코드는 유지했으며 실제 한국어 API 품질·전체 OCR 켜짐·GUI 장시간 육안 실행은 이번 검증 범위 밖이다. 자세한 조건과 측정값은 팀 공유 문서를 따른다.

검색 대상 분리 자체는 분석 속도 개선이 아니다. 문서 내부 이미지 분석은 유지하며, 변경 없는 파일의 모델 연산을 생략하는 캐시가 반복 분석 비용을 줄인다.

과거 회귀 79/86/96개, Google·DeepL 비교 결과는 작성 당시 기록으로 보존한다. 최신 결과로 혼용하지 않는다. `compare_score_floors.py`, `compare_persona_search.py`, `compare_text_models.py`에는 과거 하한 API 경로가 남아 있어 현재 회귀 명령으로 사용하지 않는다. `compare_translation_search.py --english-diagnostic`도 본문 임베더의 한국어 질의 번역을 끄는 옵션은 아니다.

## 로컬 보관 자료

`study/`, `docs/archive/`, `docs/records/`는 Git 제외 보관 자료다. 경로·기록을 유지하며 현재 안내로 재작성하지 않는다. 샘플 `test_esset/`은 제외하지 않고 `.analysis-cache/`와 개인 `.env`는 제외한다. 원시 검증 JSON의 로컬 경로는 팀원이 바로 열 수 있는 원격 첨부 링크가 아니므로 필요하면 별도로 전달한다.

검증 기록 작성 당시에는 미게시 상태였다. 후속 Git 반영은 활동 기록을 따른다. 노션에는 직접 게시하지 않았다. 현재 로컬 수정본이 포함돼야 같은 동작을 실행할 수 있다.
