# 한국 공공자료 수집과 검증

선택한 무료 API의 발급·이용 조건과 공개 범위를 먼저 확인한다. 저장소 Settings → Secrets and variables → Actions에서 필요한 키만 등록할 수 있다. 코드나 설정 파일, 브라우저 입력란에는 넣지 않는다. 키가 없으면 기존 수집은 계속된다.

`update.yml`의 한국 자료 단계만 별도 환경변수를 받는다. `scripts/kr_public.py`는 Python 표준 라이브러리로 HTTPS 원본에만 요청한다. 다른 주소로 리디렉션하지 않고 요청 주소, 오류 본문, 키를 공개 파일이나 로그에 쓰지 않는다. 명시적으로 첫 수집을 선택한 경우에만 이전 자료 없이 진행한다.

## 기준금리

- [한국은행 ECOS](https://ecos.bok.or.kr/)에서 발급받은 `ECOS_API_KEY`가 있으면 한국 기준일을 포함한 366일의 기준금리를 조회한다. StatisticSearch의 통계표 722Y001, 항목 0101000, 주기 D, 단위 연%를 사용한다. 같은 날 성공했고 차트가 있으면 다시 요청하지 않는다.
- 표시하는 등락 폭은 조회 기간 내 직전의 다른 금리 대비다. 이전 값이 없으면 등락 폭을 비운다. 수집일과 관측일을 구분하며 API가 오래됐거나 날짜가 중복되거나 최신 관측이 7일을 넘기면 이전 값으로 표시한다. 7일은 운영상 정한 점검 기준이다.
- 기존 ECOS 값이 수동 입력보다 최근이면 장애 시 해당 금리와 끝점이 일치하는 이전 차트를 사용한다. 그 외에는 config/manual.json의 입력값과 날짜가 남는다. 키를 넣지 않은 상태에서는 자동으로 새 값을 만들어 내지 않는다.
- 형식은 [ECOS 응답 예시](https://github.com/muffin-lab-it/muffin/blob/2a4b595bc036cd7cca16f8972f63dd3aba0ba9e2/src/tools/rate/fixture.json)로 대조했다. [2026-01-01~12-02 일별 보관본](https://github.com/kwjgl/finance-book/blob/e11d1fbb2c4a98493c3ceee9e16f7486554eccf6/book/data/ecos_722Y001_0101000_D.csv) 336행을 응답 형식에 맞춰 차트와 기간 전환을 시험했다. 이 값을 운영 설정에 복사하지 않았다. 실시간 API 호출은 미검증이다.

## 국내 관심 기업 공시와 연결 실적

[OpenDART](https://opendart.fss.or.kr/)의 `DART_API_KEY`가 있고 해당 관심 종목이 있을 때만 조회한다. 삼성전자 보통주(005930, 00126380)와 SK하이닉스(000660, 00164779)는 확인한 법인 번호를 쓴다. 추가한 `.KS`와 `.KQ` 종목은 고유번호 목록에서 종목 코드와 법인이 일대일로 대응해야 한다. 공시의 법인·종목·시장 구분도 확인한다. 우선주, 과거 코드 재사용, 상장 전후 변경과 이력이 모호한 경우에는 원문 대조가 필요하다.

- 고유번호 목록은 새 종목이 들어오면 다시 조회하고 성공한 목록은 24시간, 불완전한 목록은 3시간 뒤 확인한다. 고유번호 파일의 크기·내부 파일명·중복 코드를 검사하고 관심 기업의 번호만 남긴다. 공시는 새 기업과 시도한 지 오래된 기업부터 한 번에 최대 4곳, 40초 안에 다음 요청을 시작한다. 현재 종목 화면에 먼저 반영하고, 분석 이력은 다음 수집 때 직전 배포의 DART 원문과 날짜를 읽는다. 원문 화면과 이력에 한 차례 갱신 차이가 생길 수 있다.
- [네이버 공시 보관본](https://github.com/GangMo03/DArt-B_Finance_Team/blob/6c507e5195880ce77c083ccd6648a4dece588375/eval/classification_review/collection_data/raw/filings/00266961_20230101_20261031.json) 939건과 아래 두 회사의 공시를 합쳐 6,314건을 재생했다. 2026년 10월 31일을 기준으로 연결한 법인별 정기공시 8건과 주요 공시 1건을 확인했다. 번호 목록은 모의 응답이다. 같은 기간과 일치하는 연간 재무 응답이 없을 때 연결 실적은 보류한다. 이 검증은 아래 두 종목의 과거 공시일 연구 표본을 늘리지 않는다.
- [관심 기업 심층 분석](watch-research.md)의 분기 수치와 연간 현금흐름은 별도로 수집한 Yahoo Finance 자료다. DART와 출처와 기준일을 구분한다. 전년 동기와 현재의 희석주식 수에 대해 일별 분할 기록과 보통주 귀속 이익을 검증한다. 재고는 두 분기 모두 평가충당금과 기타 재고 등 세부 항목을 반영한 값이 총계와 일치해야 한다. 유동 이연수익이 유동부채보다 크면 사용하지 않는다.

- 한국 시간으로 6시간 이내의 성공한 목록을 재사용한다. 법인당 정기공시 A 730일, 주요사항보고서 B 30일을 각각 `list.json`으로 조회한다. 정정 공시도 받으며 정기공시는 최근 8건을 표시한다. 100건을 넘는 목록은 일부만 보여 주지 않는다. 013은 해당 기간에 자료 없음, 그 외 실패는 확인 대기로 표시한다. 정기공시 실패 시 직전 목록이 있으면 이전 시점을 표시한다.
- 가장 최근 12월 결산 사업보고서를 골라 `fnlttSinglAcnt.json`의 11011을 조회한다. 정정으로 접수번호가 바뀌면 다시 받는다. 한 보고서의 당기·전기·전전기 연결 손익만 사용한다. 접수번호·법인·종목·통화·기간이 다르거나 같은 항목의 금액이 충돌하면 재무 표를 비운다. 표는 억원 반올림, CSV는 원 단위다. 이 표는 SEC 재무 점수·주간 선정·AI 파일에 합치지 않는다.
- 금융감독원 원문과 공시 시각, 이용 약관, KRX 수정주가·거래정지·주식 변동 및 폐지 대가는 별도 확인이 필요하다. 접수번호 앞의 날짜를 공개일로 쓰지 않는다. 수집 단계에서는 조회일까지만 허용한다.
- 공개 보관본 [삼성전자 공시](https://github.com/GangMo03/DArt-B_Finance_Team/blob/6c507e5195880ce77c083ccd6648a4dece588375/eval/classification_review/collection_data/raw/filings/00126380_20230101_20261031.json) 4,066건, [SK하이닉스 공시](https://github.com/GangMo03/DArt-B_Finance_Team/blob/6c507e5195880ce77c083ccd6648a4dece588375/eval/classification_review/collection_data/raw/filings/00164779_20230101_20261031.json) 1,309건을 검사했다. 2023-01-01부터 2026-10-31까지 접수번호 앞 날짜가 접수일보다 이른 경우는 각각 26건, 1건이다. 2025-12-20 기준으로 목록을 자르고 [삼성전자](https://github.com/JiHoonPark96/practice/blob/2363c2cc2b1487e7a7c9d30d2683f58d690dd795/data/cache/fnlttSinglAcnt.json__bsns_year-2024__corp_code-00126380__reprt_code-11011.json) 및 [SK하이닉스](https://github.com/JiHoonPark96/practice/blob/2363c2cc2b1487e7a7c9d30d2683f58d690dd795/data/cache/fnlttSinglAcnt.json__bsns_year-2024__corp_code-00164779__reprt_code-11011.json)의 2024년 연결 손익 응답과 접수번호를 맞췄다. 2026-10-31 기준 목록과 2024년 재무를 조합했을 때는 표가 비었다. 실제 API 키로 실시간 조회한 결과는 아니다.

## 반도체 수출금액지수와 수출물량지수

- 기준금리와 같은 `ECOS_API_KEY`로 403Y001과 403Y002의 3091AA(반도체)를 조회한다. 품목명·월·기준년이 일치해야 한다. 발표 전 기간을 피하려고 최근 완료된 달까지 최대 60개월을 요청한다. 카드의 변화율은 같은 지수의 전년 동월 대비다. 차트를 누르면 선택한 기간의 변화를 볼 수 있다.
- 두 계열이 모두 있는 공통 월만 남긴다. 13개월 미만, 중간 월 누락, 조회 종료 월보다 62일 넘게 늦은 값, 이전 표보다 과거 시점, 다른 기준년은 새로 표시하지 않는다. 62일은 월별 발표 지연에 대비한 운영 기준이다. 별도 성공 자료가 있으면 날짜와 함께 이전 값으로 남긴다.
- [수출금액지수](https://github.com/aieconlab/aieconlab.github.io/blob/6438fa2661623373a62d3a737b0e35f50a3cdf02/docs/03-analysis/china-chip-exports/data/ecos_403Y001_3091AA.json)와 [수출물량지수](https://github.com/aieconlab/aieconlab.github.io/blob/6438fa2661623373a62d3a737b0e35f50a3cdf02/docs/03-analysis/china-chip-exports/data/ecos_403Y002_3091AA.json)의 공개 ECOS 응답을 각각 18개월 대조했다. 2026년 6월 543.67과 243.30, 전년 동월 179.41과 215.69에 대해 변화율은 +203.03%, +12.80%다. 2020년 평균이 100인 지수다. 이 수치로 달러 수출액이나 개별 기업 매출을 환산하지 않는다. 월간 수출입 동향의 달러 금액은 범위와 이용 조건을 별도 확인해야 한다.

## 18-7-3 · 국내 두 종목의 공시와 다음 시세

공개 파일을 직접 내려받아 점검할 때만 `scripts/kr_reference.py`를 쓴다. 네트워크, 인증값, 개인 자료는 필요하지 않다. 비교 구간은 2026-05-06~10-30이다. 두 종목 모두 날짜가 겹치는 구간을 사용했다.

| 회사 | 예상 거래일 | 첫 대조 종가·거래량 일치 | 다음 보관본 적용 후 | 정기·주요사항 공시 / 접수일 | 배포 차트와 동일 / 다름 / 범위 밖 |
|---|---:|---:|---:|---:|---:|
| 삼성전자 | 120 | 119 | 120 | 6 / 6 | 4 / 1 / 1 |
| SK하이닉스 | 120 | 119 | 120 | 12 / 10 | 9 / 1 / 2 |

- [휴장일 목록](https://github.com/jellybeom/three-line-trader/blob/3761cec82048f481a757ab14dc67946c7e26fcd8/holidays.csv)과 주말을 제외한 첫 날짜를 찾는다. 08-14 반기보고서의 경우 주말과 08-17 광복절 대체휴일을 지나 08-18이다. 종가·거래량이 양수이고 두 자료가 일치해야 비교한다. 예상 거래일의 시세 누락이나 충돌을 그다음 날로 대체하지 않는다. 같은 날 여러 보고서는 접수번호별로 남긴다.
- 비교 자료는 네이버 시세 보관본 [10월 30일 삼성전자](https://github.com/hanull01/naver-krx-universe-relay/blob/b641d445af58a69a1c33c2744b0820617c2761a9/data/monitoring-derived/2026-10-30/41355451393/rolling-history/STOCK/005930.jsonl)와 [SK하이닉스](https://github.com/hanull01/naver-krx-universe-relay/blob/b641d445af58a69a1c33c2744b0820617c2761a9/data/monitoring-derived/2026-10-30/41355451393/rolling-history/STOCK/000660.jsonl), [11월 2일 삼성전자](https://github.com/hanull01/naver-krx-universe-relay/blob/b641d445af58a69a1c33c2744b0820617c2761a9/data/monitoring-derived/2026-11-02/41533576067/rolling-history/STOCK/005930.jsonl)와 [SK하이닉스](https://github.com/hanull01/naver-krx-universe-relay/blob/b641d445af58a69a1c33c2744b0820617c2761a9/data/monitoring-derived/2026-11-02/41533576067/rolling-history/STOCK/000660.jsonl), 별도 일별 표 [삼성전자](https://github.com/Lead-Lag/NH_Futures-pioneers/blob/914b1c4496731f3cbb152d172b68067d50995b1b/week05/results/prices/005930.csv)와 [SK하이닉스](https://github.com/Lead-Lag/NH_Futures-pioneers/blob/914b1c4496731f3cbb152d172b68067d50995b1b/week05/results/prices/000660.csv)다. 11월 2일 보관본에서 바뀐 날짜는 양쪽 모두 10월 30일뿐이다. 삼성전자 거래량 19,485,781 → 19,668,075, SK하이닉스 3,769,922 → 3,859,903이다. 원출처와 변경 원인이 서로 독립적이라고 단정할 수 없다.
- [12월 19일 배포 차트](https://github.com/lwindowy/invest-dashboard/actions/runs/50397244259)와 비교한 15건 중 종가 차이는 삼성전자 10월 29일 공시 뒤 30일 220,500원(Yahoo 225,000원), SK하이닉스 10월 28일 공시 뒤 29일 1,516,000원(Yahoo 1,526,000원)이다. 06-18~10-30의 겹치는 전체 91일씩 보면 각 26일과 31일이 다르다. 거래시장·마감 시점·수정 기준의 확인이 필요하다.
- 이 대조는 KRX 원문이나 공식 수정주가의 인증 절차가 아니다. 공식 거래정지, 당시 코드 변경, 상장폐지 대가, 원문 접수 시각이 확인되지 않았다. 수익률·적중률·국내 최종 선정은 계산하지 않는다.

공시 목록은 위 회사별 보관본에서 `corp_code, stock_code, corp_cls, report_nm, rcept_no, rcept_dt`만 남겨 한 줄 한 건의 JSONL로 준비한다. 일별 표는 파일명에 해당하는 종목을 사용하고 시장·종목코드는 네이버 보관본과 DART에서 확인한다. 11월 2일 수정본을 빼고 실행하면 당시 충돌도 확인할 수 있다. SK하이닉스는 종목코드 000660과 법인코드 00164779를 쓴다.

```bash
python scripts/kr_reference.py --ticker 005930.KS --start 2026-05-06 --through 2026-10-30 \
  --filings 00126380.jsonl --holidays holidays.csv --primary 005930.jsonl \
  --revised 005930-later.jsonl --compare 005930.csv --dashboard dashboard.json
```
