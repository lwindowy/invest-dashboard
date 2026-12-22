# 전 산업 발굴의 자료 출처와 재현 방법

[사업별 발굴과 검증](business-report.md) · [기존 결과와 읽는 법](market-report.md) · [선정 규칙과 가정](market-validation.md) · [관심기업 분석](watch-research.md)

## 현재 기업 자료

기존 [갱신 작업](../.github/workflows/update.yml)이 30분마다 실행을 시도한다. [수집기](../scripts/fetch_data.py)가 관심기업·산업 분석 자료를 준비한 뒤 [전 산업 수집](../scripts/market_refresh.py)을 호출한다. 전 산업 비교는 마지막 미국 장 마감일이 바뀌면 다시 하고, 같은 장 마감일이면 정상 시 24시간, 자료 지연·실패 시 4시간 뒤부터 재시도한다. 미국 동부 시각 17시 전에는 그날의 종가를 사용하지 않는다. 재무 묶음은 정상일 때 최대 23시간 재사용하며, 생성 후 4일이 지나면 새 선정과 이력 기록을 중단한다. 앞선 장 마감의 가격도 같은 방식으로 처리한다. 확인하는 것은 달력과 자료의 날짜다. 제3자 자료의 배포 시각과 지연은 보장할 수 없다.

| 확인하는 값 | 출처와 대조 방법 |
| --- | --- |
| SEC 회사 번호·공시·분기 수치 | [공개 공시 보관본](https://github.com/loosygoosie/sec-dataset)에서 발행사별로 연결한다. 12월 22일 한국 시간에 확인한 [2026-12-20 자료](https://github.com/loosygoosie/sec-dataset/tree/5dc790e73f371f336a633562243b4fbd2ba1c24c/data)와 과거 검증의 고정본은 다르다. 종목별 링크는 [SEC 공시 원문 목록](https://www.sec.gov/edgar/search/)으로 연결된다. 직접 공시자료와 같은 기간·접수번호에서 큰 차이가 나면 표시하고 동종군에서 제외한다. |
| 종가·거래대금 | [날짜별 종가](https://github.com/thecaliskan/stock-data/tree/master/stock)의 미국 거래일과 종목 중복, 시가·고가·저가·종가·거래량과 SPY·QQQ를 검사한다. 정상 가격 4,000개 미만이면 그 파일을 건너뛴다. 실패한 날에 당일 가격을 만들어 내지 않는다. |
| 시가총액과 선행 PER | [미국 주식 보조표](https://github.com/iamping/us-stock-data/blob/main/data/us_rs_list.csv)와 [선행 배수](https://github.com/fcesterbics/Data_Stock/blob/5189b2d72687330acf660b8c50075438b094f517/Stock_Screener_PRO.csv), 기존 산업 비교의 같은 날 시세를 대조한다. 날짜가 없는 자료는 같은 종가, 회사명, 총액 등 [출처별 일치 조건](../scripts/market_sources.py)을 검사한다. 선행 배수는 확인되는 경우 참고값으로만 쓴다. |
| 임원·감사·보상·계약·목표와 자금 조달 | [기존 공시 수집](research-method.md) 및 [추가 근거 대조](../scripts/market_evidence.py)를 거친 항목만 표시한다. 위임장 접수가 곧 보상액 확인을 뜻하지 않는다. [유동성 검사](../scripts/market_funding.py)는 이자부 부채와 유동부채를 구분한다. |
| S&P 500 대조와 관심기업 연결 | 현재 산업 지도의 기업 번호와 종목 코드, 등록 보고서의 기업 번호를 확인한다. 종목 변경이나 다른 주식 종류는 따로 표시한다. 현재 지수와 관심기업 목록을 과거 편입 조건으로 사용하지 않는다. |

[배포 검사](../scripts/refresh_check.py)는 비교 기준, 신규·이탈 이력, 신규 명단과 이미 끝난 평가, 산업 편중·중복, 저장 파일의 전체 내용을 대조한다. 최초 관측과 추적 기록은 `dashboard.json`의 `marketResearch`에 있다. `market-research.json`은 다음 수집에서 재사용하는 파일이다. 브라우저는 목록 진입 시 `market-list.json`, 개별 기업을 열면 해당 묶음 `market-detail-00.json`~`market-detail-31.json` 중 하나를 읽는다. 과거 검증은 그 화면을 열 때만 필요한 자료를 읽는다. 원본과 따로 받은 파일의 기준이 다르면 혼합해서 쓰지 않는다. 분석용 전체 파일이 사라져도 지난 대시보드 안의 관찰 기록과 비교 기준은 유지한다.

### 세부 사업과 매출 비중

주력 사업의 근거와 한계는 [사업별 보고서](business-report.md)에 있다. [분류표](../config/business_industries.csv)의 SIC와 업종명은 중복 없이 연결한다. [개별 분류](../config/business_profiles.csv)의 `accession`은 기준 공시 번호이며 `filed`는 적용 시작 시점이다. 새로 확인한 기업의 CIK, 종목 코드, 회사명, SIC와 공시 시점을 대조한다. 확인하지 못한 매출 비중과 점수는 넣지 않는다.

[보완용 10-Q 자료](https://github.com/w91474575-cloud/Stock-database/tree/127e4286e050e5630678a744990add4a05c2b488)에서 기업 번호별 폴더와 분기 parquet 파일이 있는 상위 경로를 `FILINGS`로 둔다. 아래 명령은 이번 보고서의 12월 20일 공시 묶음으로 [추가 62건](../config/business_products.json)을 재현하는 예다. 이 작업에는 아래의 DuckDB가 필요하다. 다른 분기로 갱신할 때는 이번 파일과 달라질 수 있다.

```bash
target=$(mktemp -d)
python scripts/business_products.py "$FILINGS" "$PAGES_DATA/market-research.json" "$target/products.json"
cmp "$target/products.json" config/business_products.json
```

[가져오기 코드](../scripts/business_products.py)는 제품과 부문 원문이 겹치는 기업에 공시별로 고정한 표시 기준을 사용한다. 새 공시에서도 같은 구조라고 추정하지 않는다. [기존 매출 내역](../config/revenue_drivers.json)과 합쳐 최신 분기의 연결 매출과 전년 동기 매출 양쪽이 일치하는 경우만 표시한다. 분류나 계산 규칙을 바꾸면 `business_discovery.revision()`의 버전 접두사를 올린다. 분류표·공시 자료 파일의 내용 변경은 자동으로 감지된다.

### 배포 전 기존 자료로 시험하기

정상 배포본의 `data` 디렉터리를 원본으로 둔다. 작업용 복사본에서 실행한다. 날짜가 오래된 파일은 현재 인터넷 자료와 맞지 않을 수 있다. 같은 날짜의 정상 캐시가 있으면 수집을 생략한다. 이전 대시보드를 편집하거나 실제 운영 이력을 초기화하지 않는다.

```bash
python -m pip install -r scripts/requirements.txt
target=$(mktemp -d)
cp -R "$PAGES_DATA" "$target/data"
python scripts/market_refresh.py --folder "$target/data"
python scripts/refresh_check.py --folder "$target/data" --prev "$PAGES_DATA/dashboard.json"
bash scripts/check.sh --data "$target/data" --chromium /usr/bin/chromium
python tests/business_views.py --data "$target/data" --chromium /usr/bin/chromium
```

마지막 명령은 새 분류와 상세 묶음이 생성된 경우의 추가 검사다. 기업별로 새 화면과 기존 기준 화면을 각각 생성해 목록과의 일치, 수치 표시 오류와 CSV의 열 수를 대조한다. 화면 폭·버튼·파일 다운로드 확인은 앞의 `check.sh`가 담당한다.

## 과거 자료를 고정한 범위

과거 자료는 매번 내려받지 않는다. 보관본을 아래 경로에 준비해 로컬에서 재현한다. 주요 입력을 풀면 약 8GB, 중간 파일과 결과에 추가 공간이 필요하다. 원시 파일에는 제3자의 이용 조건이 적용되므로 원본을 이 저장소에 올리지 않는다. 당시 SEC 공시를 보관한 공개 자료도 범위가 서로 다르다. [SEC 재무자료 설명](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets)을 참고한다.

| 경로 변수 | 사용한 고정본 | 입력 형태와 용도 |
| --- | --- | --- |
| `FSDS` | [미국 재무제표](https://github.com/giladwasserman-cmyk/mf-sec-data/tree/b36a681b0ea2851a09b64238edcf519883045dce/data) | `data` 아래 `sub`와 `num`. 접수일부터 기간을 정렬한다. |
| `CASH` | [현금흐름 등 보완 자료](https://github.com/nolanCishim/sec-financial-statements/tree/e6bb54a4cc5847bbfaf89c2fee28ca777e332625/data) | `data`. 같은 공시에서 연결 기준 수치가 구분될 때만 보완한다. |
| `LISTS` | 아래 9개 파일 | 과거 회사 번호, 종목 코드, 당시 가격·시총 표를 보관한다. |
| `DAILY` | [날짜별 시장 종가](https://github.com/thecaliskan/stock-data/tree/874025834cc17624ec8cd01e14ddb26b7b29ac78/stock) | `stock/YYYY-MM-DD.json`이 담긴 `stock`을 지정한다. 2022-02-02~2026-11-12 연속 1,200거래일을 사용한다. |
| `OLD_PRICES` | [이전 종목별 시계열](https://github.com/wumiq/us_stock_eod/tree/9fa99a9b654210ad4a13b05b5d9fe97c8215186c) | `A/A.csv` 등 첫 글자별 디렉터리의 상위 경로다. 과거 자료의 생존 편향과 분할을 그대로 믿지 않고 겹치는 종가와 주식 수를 검사한다. |
| `SEC_DATA` | [회사와 사건별 공시](https://github.com/loosygoosie/sec-dataset/tree/5a83d26010905e70a70667a9f0c0f80abe8c20c2/data) | `companies`와 `events`가 있는 `data`. 후속 분할, 종목 변경 및 상장 종료를 대조한다. |
| `EXITS_CSV` | [상장 종료 자료](https://github.com/quotelinks/us-delisted-companies/blob/eb0f8e91030a405636098b2c77b44348d5753612/delisted_companies.csv) | 원본 CSV 파일 자체를 지정한다. 이름, 시기, 회사 번호, 공시와 조건을 대조한다. |

상장 종료 자료 제공자는 [Quotelinks](https://www.quotelinks.com/delisted-stocks-report.html)다. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)에 따라 위 고정본에서 해당 기간을 추려 회사 번호와 SEC 서류를 연결하고 단순 현금 거래의 추정 수익률을 계산했다. 추가 실험에서 고정 주식 교환 비율과 명시된 현금을 사용했다. 자료 제공자가 이 계산이나 결과를 보증하지 않는다. 현금 대가를 공시에서 직접 대조한 경우, 요약에 의존하는 경우, 소각, 확인 불가를 구분한다. 상장폐지 전체를 포괄하는 총수익 데이터베이스는 아니다.

### 과거 명단 준비

아래 파일을 줄바꿈·인코딩을 바꾸지 않고 표시된 이름으로 `LISTS`에 저장한다. GitHub 링크는 파일 상세 화면이므로 원본 파일을 받는다. [기업 목록 검사](../scripts/market_selection.py), [이전 목록 검사](../scripts/inflection_panel.py), [2020~2021년 명단 검사](../scripts/market_vintages.py)가 원본 해시를 확인한다.

- [sec-2021.json](https://github.com/franklinyin1/investment-analyzer/blob/670279175148a2e869e1348dd304f5d5407deb9f/useful-files/company-tickers.json)
- [sec-2023.json](https://github.com/khalidelassaad/sec-jupyter/blob/7b787b1506a1145c20f829a4a3cc7d249acdeaba/company_tickers.json)
- [sec-2024.json](https://github.com/YevhenChementsov/node-update_frequency-test/blob/362a776919886ca9c250e8d5db02dc9150831762/downloads/company_tickers_exchange.json)
- [list-2020b.txt](https://github.com/tdp-datsci/financial/blob/00f9baa500293d1365948ce3330a685da8c937be/ticker.txt)
- [list-2021a.txt](https://github.com/Jacob-Lisner/edgar_data/blob/87dd781274b608002614ad9797c841796e15bc9e/ticker_to_CIK.txt)
- [screen-0.csv](https://github.com/jeremylliu/Stock-Algorirthm/blob/70a50ebcfc3a8313407443b6a6f7f2d52b6cf3b5/nasdaq_screener_1608254942356.csv)
- [screen-1.csv](https://github.com/paulbaron/Le_Bot_Francais/blob/006522e2ee06c4109d28d005fecda78ff2f418b0/RawData/nasdaq_screener.csv)
- [screen-2.csv](https://github.com/snowshine/mads-591-milestone1/blob/4a27305dff24570ed6f75ec76e00617401126ca0/nasdaq_screener_all.csv)
- [screen-4.csv](https://github.com/moevm/nosql1h21-stock/blob/75c6e44b048cd782b9d2d06215c94d65cf74d0e9/scratching_yahoo_finance/screener_files/nasdaq_screener_1630383874831.csv)

### 전체 오프라인 재현

저장소 루트에서 위 경로 변수를 지정한다. `NEW_OUTPUT`은 아직 만들지 않은 경로로 지정한다. 재현 시 Python 3.12.14와 다음 패키지를 사용했다. 일상 갱신에는 과거 자료를 합치는 DuckDB가 필요 없다.

```bash
python -m pip install -r scripts/requirements.txt
python -m pip install duckdb==2.0.1 numpy==2.5.5
NEW_OUTPUT="$PWD/../market-audit-01"
bash scripts/reproduce_market.sh "$FSDS" "$CASH" "$LISTS" "$DAILY" "$OLD_PRICES" \
  "$SEC_DATA" "$EXITS_CSV" "$NEW_OUTPUT"
```

[재현 스크립트](../scripts/reproduce_market.sh)는 새 디렉터리에만 쓴다. 파일이 빠졌거나 기준 해시가 다르면 중단한다. 수익을 계산하기 전에 두 시기의 선별 입력과 비교 대상을 따로 저장한다. 결과 비교에서 차이가 나면 기준 해시를 먼저 바꾸지 말고 입력의 이름·압축 해제·원본 경로와 자료 시점을 확인한다.

| 단계 | 확인하는 파일과 중요 기준 |
| --- | --- |
| 회계 | `base.cash.parquet` → `enriched.parquet` → `panel.jsonl.gz`. 같은 접수번호, 결산 기간, 연결 금액을 맞춘다. `market_analogs.json`은 [보관본](../scripts/market_analogs.json)과 비교한다. |
| 가격 단위 | `quotes.npz`, `units.json`. 2024년 2월에 일괄 보관한 과거 가격에는 그 뒤에 알게 된 주식 분할이 반영된 경우가 있다. 첫 판단일 이하의 겹치는 가격과 해당 판단일까지의 주식 수로 대조한다. |
| 판정 | 2022~2025년 분기별 `frozen.jsonl.gz`와 2020~2021년 4회 `sealed.jsonl.gz`. 두 자료의 검증 방식이 달라 아래 명령으로 각각 확인한다. 구매 업종, 규모 대조군, 투자비 범위 및 적자기업 조건도 별도로 남긴다. |
| 결과 | `studies` 아래 [주 검증](../site/studies/market-validation.json), [개별 건](../site/studies/market-records.json), [장기 검증](../site/studies/market-vintages.json), [장기 개별 건](../site/studies/market-vintage-records.json), [모의 운용](../site/studies/market-portfolio.json), [종목 변경과 교환](../site/studies/market-continuity.json)을 저장소와 바이트 단위로 비교한다. |
| 실전 장부 시험 | 마지막에 월별 추적과 회사별 첫 판단 기록을 과거 가격으로 재생한다. 게시 뒤 실제 발생한 수익과 구분한다. |
| 사업 기준 검증 | [판정 저장](../scripts/business_freeze.py)에서 두 표본을 결합해 `business-decisions.jsonl.gz`를 먼저 만든다. [결과 대조](../scripts/business_study.py)는 판정과 기존 결과의 해시를 확인한 뒤 [요약](../site/studies/business-validation.json)·[최근 표본](../site/studies/business-recent.json)·[이전 표본](../site/studies/business-older.json)을 만든다. 이 세 파일을 포함해 총 9개 결과 파일을 비교한다. |

사업별 과거 검증은 제출 당시의 SIC와 재무 자료를 사용한다. 현재의 기업별 분류와 외부 업종명, 제품 매출표와 계약 잔액을 소급하지 않는다. 과거 근거가 없는 병목 수혜의 탈락 사유도 저장하지 않는다. 판정 파일의 압축 해제 후 SHA-256은 `bde96023b6010f6d2524d733bf1ef536794fda53f0b45e7f645e80ed9028e5b3`이다. 판정 규칙 변경 시 저장된 결과에 맞추기 위해 해시만 교체하지 않는다. 변경 전후의 대상과 분류, 선정 사유, 미확인 수와 성과를 비교해 새 보고서에 남긴다.

첫 자료는 [주 검증 코드](../scripts/market_trials.py)와 같이 각 줄의 JSON 키를 정렬하고 공백·줄바꿈을 뺀 뒤 순서대로 합친 값을 검사한다. 두 번째 자료는 [장기 검증 코드](../scripts/market_five.py)와 같이 압축을 푼 원본 바이트를 그대로 검사한다.

```bash
python - "$NEW_OUTPUT" <<'PY'
from pathlib import Path
import gzip, hashlib, json, sys

folder = Path(sys.argv[1])
primary = hashlib.sha256()
with gzip.open(folder / "frozen.jsonl.gz", "rt", encoding="utf-8") as lines:
    for line in lines:
        primary.update(json.dumps(json.loads(line), sort_keys=True, separators=(",", ":")).encode())
vintage = hashlib.sha256(gzip.decompress((folder / "sealed.jsonl.gz").read_bytes()))
assert primary.hexdigest() == "fc903150692e1c2462ce092b5d56b4fa108754a4b29dab358a52ea17b0c56af2"
assert vintage.hexdigest() == "a351a8e156cd9f56f4b12a373b4a4d7f48ecc46d297a2f53e8e7ba6ab0ab3941"
print(primary.hexdigest(), vintage.hexdigest())
PY
```

### 규칙 변경 시

- 연구를 시작할 때 [원래 기준](https://github.com/lwindowy/invest-dashboard/commit/0eff6b6)을 기록했다. 다른 기준은 같은 자료로 결과를 본 뒤 떠올린 경우가 있다. 최초 기준·추가 가설·배포 뒤 관찰을 구분한다. [가설별 검증](market-validation.md)의 조건을 바꾼다면 변경 이유, 수정 전 결과, 적용 시작일을 보존한다.
- 간격이 같은 시점끼리 비교하고 자료가 없는 기업의 분모를 유지한다. 이전에 유리했던 종목을 고르거나 지금 상장된 기업만으로 과거 목록을 채우지 않는다. 분할·상장 종료 조건과 엇갈리는 경우에는 [판정 후 대조 코드](../scripts/market_outcomes.py)와 원문을 다시 확인한다.
- 미래에 추가되는 휴장일과 임시 휴장은 [거래일 표](../scripts/market_sessions.py)를 갱신한다. 새 기준으로 과거에 저장한 최초 판단·만기 결과를 소급해서 바꾸지 않는다.
