# 실제 파일 증분 분석 검증 샘플

> 최신 정정·재검증: [CONTROLLED_ANALYSIS_VALIDATION_2026-12-08.md](../../docs/CONTROLLED_ANALYSIS_VALIDATION_2026-12-08.md). 624초/635초와 단회 30.9%만으로 속도 개선을 확정하지 않는다. 아래 과거 실측은 이력이며 현재 판단은 공통조건 반복 결과를 따른다.

2026-12-08(KST). 다운로드 원본 7개와 사진을 문서에 넣은 검증용 사본 4개입니다.
기존 샘플은 이동·수정하지 않았습니다. `sources.json`에 다운로드 URL·크기·SHA-256을 기록했습니다.

| 파일 | 출처·구성 |
|---|---|
| cat.jpg | [Cat August 2010-4](https://commons.wikimedia.org/wiki/File:Cat_August_2010-4.jpg), Alvesgaspar, [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) |
| dog.jpg | [YellowLabradorLooking new](https://commons.wikimedia.org/wiki/File:YellowLabradorLooking_new.jpg), 사진 Elf, 수정 FT2/Djmirko, [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) |
| fruits.jpg | [OpenCV 샘플 원본](https://github.com/opencv/opencv/blob/4.x/samples/data/fruits.jpg) |
| dummy.pdf | [W3C PDF 테스트 파일](https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf) |
| images_handout.pdf | [Wikimedia 안내문 원본](https://commons.wikimedia.org/wiki/File:Adding_Images_to_Articles_handout.pdf) |
| sample.pptx, cropped.pptx | [Apache POI REL_5_4_1 테스트 자료](https://svn.apache.org/repos/asf/poi/tags/REL_5_4_1/test-data/slideshow/), 원래 이름 sample.pptx 및 54542_cropped_bitmap.pptx |
| cat_visual.pdf/pptx, dog_visual.pdf/pptx | 위 고양이·강아지 사진을 넣은 글 없는 문서. 사진의 저작자·CC BY-SA 3.0 표시를 유지하며, PDF 컨테이너화/PPTX 삽입만 수행했습니다. 독립적으로 다운로드한 원본 문서는 아닙니다. |

다운로드 원본 사진의 픽셀은 수정하지 않았습니다. 검증용 PDF 생성 시 JPEG 재인코딩이 발생할 수 있습니다.
검증 보고서: [실제 모델 추가·변경·삭제 검사](../../docs/REAL_INCREMENTAL_VALIDATION_2026-12-08.md).

코드 정리 후 전체 폴더 재검증과 현재 제한은 [팀 공유 문서](../../docs/TEAM_CHANGE_SUMMARY_2026-12-08.md)를 따른다. 기존 11개 샘플의 바이트는 이번 문서 정리에서 변경하지 않았다.

final 폴더의 최초 분석 최적화 전후 비교: [최신 실제 모델 보고서](../../docs/FIRST_ANALYSIS_OPTIMIZATION_2026-12-08.md). 샘플 파일의 바이트는 유지했다.
