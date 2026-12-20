# 일정과 실적 발표 기록

## 날짜에 맞는 실적

- Yahoo Finance 실적은 종목과 한국 날짜가 같은 행을 사용한다. 기존 이번 주 화면은 지난 발표에도 다음 분기 예상 EPS를 붙였다. 12월 19일 배포 보관본에서 오라클의 한국 날짜 12월 15일은 예상 1.89달러, 실제 2.04달러, 발표 후 주가 +9.9%다. 다음 발표 예정인 2027년 3월 12일의 예상치는 2.07달러다.
- 한 날짜에 예정과 결과가 모두 있으면 결과를 우선한다. 동일한 종목·날짜의 결과는 한 번 세고 오늘 나온 결과를 향후 일정에서 뺀다. 실제 EPS 0은 결과로 인정한다. 주가와 비교 지수의 기준일 및 반응일이 모두 같을 때만 초과 변화를 계산한다. 양쪽 기준일이 발표일에서 7일을 넘게 벌어지거나 종가가 0 이하면 계산을 멈춘다.
- 지난 45일 실적은 보관된 일정과 이번에 확인한 결과를 합친다. 실적만 못 받으면 기존 발표 이력에 이전 자료 표시를 붙인다. 같은 날짜 자료가 없으면 당일 EPS 칸을 비운다. 시간 미정은 시각을 추측하지 않는다.

## 발사 예정

- [The Space Devs의 이용 안내](https://github.com/TheSpaceDevs/Tutorials/blob/705f121f9794b21799105309dcc9c98746632560/faqs/faq_TSD.md)는 무료 이용과 부가 가치를 더한 공유를 허용하며 시간당 15회까지 요청할 수 있다고 설명한다. [공식 FAQ](https://github.com/TheSpaceDevs/Tutorials/blob/705f121f9794b21799105309dcc9c98746632560/faqs/faq_LL2.md)에 따르면 완료 건도 24시간 남을 수 있다.
- Launch Library 2의 `2.3.0/launches/upcoming/?limit=50&mode=list&hide_recent_previous=true`에 6시간마다 최대 한 번 요청한다. 오류가 나면 1시간 동안 다시 호출하지 않는다. 시간은 이전 배포본의 조회 시각을 기준으로 관리한다. 이미지와 설명 원문은 복제하지 않는다.
- 가까운 50건 중 미래 30일 이내이고 시각의 정확도가 시간·분·초인 일정만 한국 시간으로 변환한다. Go for Launch는 발사 예정, To Be Confirmed는 확인 중으로 표시한다. 잠정 시각은 변경될 수 있다. 해당 시각이 지나거나 수집 후 24시간이 지난 경우 다음 화면 표시와 파일 내보내기에서 제외한다. 성공한 발사 건수로 간주하지 않으며 주간 후보와 자동 알림에 쓰지 않는다.
- 공개 보관 응답 [9월](https://github.com/apresmoi/glyphcss/blob/0a29b54d5f6cc122b7f7942c64fccaa5c58ec60f/website/src/features/maps/services/fixtures/live/launch-library-upcoming-24h.json), [10월](https://github.com/ChPuru/Familiar/blob/1cf546d1b842f4f4ab4ed49e174018bfdbe8f6f9/crates/fam-cosmos/fixtures/feeds/ll2_upcoming_normal_2026-10-27.json), [12월](https://github.com/moecode-c/SpaceNova/blob/717aa590509750baf2d8a8c717cb4796088f3d07/server/modules/ingest/samples/launch-library/upcoming.json)에서 완료·월 단위 4건을 제외하고 5건이 남았다. [12월 19일 보관본](https://github.com/arcazj/openbexi_earth_orbit/blob/b76f0ce2984c754f52e1ad9af84381b84cf6cb5b/json/launches/upcoming.json)은 정리된 상태명과 정밀도를 응답 필드에 맞춰 처음 50건을 재생했다. 같은 날 19시 UTC 기준 14건을 표시했다. 실시간 호출은 작업 환경에서 HTTP 403으로 확인하지 못했다.

## 캘린더 내보내기

화면에서 달과 종류를 고른 뒤 ‘선택한 일정 받기’를 누른다. `.ics` 파일은 해당 시점의 종일 일정 모음이다. 실적과 발사는 한국 날짜, 미국 거시 발표는 원본 현지 날짜를 유지한다. 휴대폰이나 별도 앱에 자동으로 쓰거나 알림을 만들지 않는다. 원본이 변경되면 이전에 가져온 일정도 직접 확인해야 한다.

2026년 12월 15건, 실적 제외 후 14건과 다음 달 2건을 브라우저에서 다운로드해 별도 iCalendar 파서로 대조했다. 한글 줄 접기, 월말·연말, 특수 문자, 같은 종목의 중복은 단위 검사에도 포함한다.

## 직접 등록하는 일정

캘린더에서 **일정 등록**을 누른다. 종류·제목·원문 날짜와 상태(잠정, 일정 공지)를 정하고 공개 HTTPS 주소를 붙인다. 날짜는 공지에 적힌 달력 날짜로 유지한다. 주소 형식과 중복 여부를 검사한다. 원문을 자동으로 읽거나 내용의 진위를 판단하지 않는다.

| 종류 | 기록할 날짜 | 확인할 점 |
|---|---|---|
| IPO | 첫 거래 예정일 | 신고서 제출일·공모가 확정일과 구별 |
| PDUFA | 회사가 공지한 FDA 심사 목표일 | 연기 가능, 허가 여부 미정 |
| 임상 발표 | 회사·학회가 공지한 결과 발표 예정일 | 임상 등록 자료의 연구 종료일과 구별 |

이 일정은 해당 브라우저에만 저장한다. 브라우저 자료를 지우면 사라지며 기기 간에 동기화되지 않는다. 변경·취소 시 목록에서 수정하거나 삭제한다. **직접 등록한 일정은 기본 내보내기에서 빠진다.** 포함을 선택하면 해당 달과 필터에 맞는 일정이 파일에 들어가므로 외부 앱으로 가져오기 전에 내용을 확인한다. 공개 링크에 계정 정보나 접근 토큰을 넣지 않는다.

[코어위브 상장 공지](https://www.coreweave.com/news/coreweave-announces-pricing-of-initial-public-offering)의 [공개 보관 자료](https://github.com/ariana-dot-dev/battleships/blob/d69ea8f825e1e08728cf63abef8fc91e9e6459c7/research/funding/coreweave.json)에 있는 2025년 3월 28일을 사용해 날짜 유지와 파일 포함 여부를 검증했다. 전체 시장의 IPO·FDA·학회 자동 일정은 제공하지 않는다.
