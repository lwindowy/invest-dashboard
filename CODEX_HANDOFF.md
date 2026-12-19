# 투자 대시보드 | Codex 인수인계

2026-12-20 한국 시간 기준 · [저장소](https://github.com/lwindowy/invest-dashboard) · [운영 사이트](https://lwindowy.github.io/invest-dashboard/) · [PR #60](https://github.com/lwindowy/invest-dashboard/pull/60)

> **기준 시점 기록** · 투자 대시보드의 설계와 검증을 이어가기 위한 문서다. 현재 요청과 관련된 항목을 확인하고, 개발에 앞서 최신 브랜치와 PR 상태를 대조한다.

## 1. 처음 5분에 확인할 것

| 대상 | 확인 시점의 상태 | 인수자가 할 일 |
|---|---|---|
| [main](https://github.com/lwindowy/invest-dashboard/tree/b0fd4f5c3fe3c599772e8ed0bbc3b6aa0186a522) | `b0fd4f5` · #59 병합, 18-6차 공급사 근거 대조 | 현재 HEAD 및 최근 Pages 배포 성공 여부를 따로 확인 |
| [feature/financial-replay](https://github.com/lwindowy/invest-dashboard/tree/e87c12ee8328fda780b19030ba64f3ca7aeeb291) | `e87c12e` · #60 열림, 18-7차 1~2단계 | base와 head, 리뷰, CI, 변경 파일을 다시 조회. 미병합 기능을 운영 기능으로 설명하지 않기 |
| [ai-results](https://github.com/lwindowy/invest-dashboard/tree/ai-results) | `e6d1284` · 뉴스 분류 결과 커밋 | 결과 전용 브랜치. 코드 개발 기준으로 쓰거나 main과 일괄 병합하지 않기 |

**읽는 순서** · 루트의 AGENTS.md와 HANDOFF.md → README.md의 ‘새 대화에서 이어가기’, ‘나중에 할 일’ → CHANGELOG.md → [docs/opportunities.md의 PR 버전](https://github.com/lwindowy/invest-dashboard/blob/e87c12ee8328fda780b19030ba64f3ca7aeeb291/docs/opportunities.md) → #60의 코드와 테스트. 문서 날짜를 확인한다. 11월 인수인계와 12월 12일 문서에는 이후 기회 발굴 기능이 빠져 있다.

- **아직 열려 있으면** #60의 변경 파일과 테스트를 먼저 검토한다. main에 같은 기능을 다시 작성하지 않는다. 후속 구현에 #60이 필요하면 병합을 기다릴지 해당 head에서 별도 작업할지 사용자에게 설명한다.
- **이미 병합됐다면** 현재 main에서 실제 반영 여부를 확인하고 새 작업 브랜치를 만든다. squash 병합은 해시가 다를 수 있다.
- **병합 없이 닫혔다면** 대체 PR과 닫힌 이유부터 찾는다. 원본 브랜치를 되살리거나 덮어쓰지 않는다.

로컬 체크아웃에서 원격 참조가 이미 있다면 다음으로 차이를 확인한다. 참조가 없으면 GitHub의 PR Files changed를 사용한다.

```bash
git status --short --branch
git log -5 --oneline --decorate
git branch -a
git diff --stat origin/main...origin/feature/financial-replay
```

## 2. 어떤 판단을 돕는 도구인가

기존 구현에서 읽히는 목적은 산업 변화가 기업 실적에 연결되는 과정을 추적하고, 가격에 이미 반영된 기대와 가설이 틀릴 조건을 함께 점검하는 것이다. 이 해석을 사용자가 확정한 투자 성향이나 매수 규칙으로 간주하지 않는다.

**예시** · 데이터센터 전력 수요가 늘었다면 먼저 전력·냉각 중 어디가 실제 제약인지 찾는다. 공급사의 생산·증설·판매 문장을 찾고 해당 제품과 연결되는 계약인지 본다. 반대 근거가 있으면 같이 남긴다. 마지막으로 매출 성장, 마진, 희석과 현재 가격이 요구하는 성장을 대조한다. 계약 총액을 회사 매출로 환산하거나 단어가 많이 등장한 기업을 자동 승인하지 않는다.

| 사용자가 묻는 질문 | 기존 기능과 확인할 근거 |
|---|---|
| 지금 무엇이 달라졌나 | 홈의 주간 카드·시장 국면·뉴스·일정·알림, 거시경제의 금리·신용·물가·고용·환율 |
| 어느 산업이 제약을 받나 | 산업 지도, 설비투자, 정책·연구·채용, 병목 가설과 반론, 공급사 공시 |
| 어느 기업이 이익을 남기나 | 스크리너, S&P 500 안팎 탐색, SEC 재무·연차보고서, 동종 기업·세부 사업 비교 |
| 좋은 실적이 이미 가격에 반영됐나 | 필요 EPS 성장률 역산, PER 민감도, 실적 예상치 복기, 1·3·5년 시나리오와 손익비 |
| 무엇이 내 판단을 바꾸나 | 촉매 일정과 발표 후 반응, 가설·반론·재점검 기준, 분기 변화와 수동 판단 기록 |
| 실제로 잘 골랐나 | #60의 재무 심사 재현과 주간 승인 기록. 최종 발굴 적중률은 아직 산출할 수 없음 |

개인 가설은 브라우저 **localStorage**에 저장된다. 기기 간 자동 동기화가 없고 브라우저 데이터 삭제 시 사라진다. 같은 프로필의 다른 사람에게 보일 수 있다. 저장 키나 구조를 바꾸기 전 기존 값의 이관과 복원 방안을 세운다. 사용자가 직접 내린 판단을 자동 신호로 덮어쓰지 않는다.

## 3. 개발 경과와 현행 구조

| 작업 묶음 | 확인되는 범위 |
|---|---|
| 초기~#34 | Pages 배포, 거시·종목·산업·캘린더, 관심 종목 관리, SEC 재무, 뉴스 분류·회사 소개, 한국어 뉴스 제목과 KAP 오인 수정 |
| #35~#43 | 투자 기간과 위험 등급, 기회 발굴, 현금흐름·상대가격, 산업 병목, 성장 기대·실적 복기, 촉매, 가설 추적, 손익비와 대형주 탐색 |
| #44~#48 | 리서치 요약, 숨은 기회, 경쟁력, 주간 홈, 일일 재무 심사와 정성 검토 |
| #49~#54 | 연차보고서 근거 검색, 세부 사업 비교, 해외 커뮤니티, 산업 순환과 목록 밖 탐색, 연구 일지, 기업 펀더멘털 |
| #55~#59 | 해외 자료의 표현 변화, 산업 간 파급, 실적·채용, 연방 계약·보조금, 병목별 반증과 공급사 검증 |
| #60 | 미국 중심 심사, 한국 비교 표본, 과거 재무·공시 재현, 실시간 최종 선정 기록. 작성 시점 미병합 |

단계명과 PR 번호는 다르다. ‘19차’는 #54에서 먼저 다뤘다. 18-7차 이후에 19차를 새로 구현해야 한다고 가정하지 않는다. 부록의 링크로 원래 변경 범위를 확인한다.

### 파일을 찾는 지도

| 작업 | 먼저 열 파일 |
|---|---|
| 종목·지표·화면 순서·시장 판단 기준 | `config/dashboard.json`, `config/manual.json`, `config/glossary.json` |
| 공시 근거가 있는 투자 논리 | `config/thesis.json`, `scripts/thesis.py` · 사실 문장별로 SEC 또는 회사 원문 출처 번호 유지 |
| 기본 수집·재무·화면 | `scripts/fetch_data.py`, `sec.py`, `financials.py`, `screener.py` · 화면은 `site/index.html`, `site/app.js`, `site/style.css` |
| 산업·재무 심사 | `scripts/sectors.json`, `daily_review.py`, `research_reviews.json`, #60의 `kr_peers.py` |
| 공시·상대 비교·산업 근거 | scripts 아래 `filing_review.py`, `peer_review.py`, `community.py`, `industry_sources.py`, `industry_links.py`, `capital_flows.py`, `bottlenecks.py`, `suppliers.py` |
| 연구 일지·통지 | `scripts/research_digest.py`, `notify_review.py` |
| #60 재현·기록 | scripts 아래 `financial_replay.py`, `audit_examples.py`, `industry_replay.py`, `weekly_audit.py`, `replay_summary.json`, `industry_cases.json` |

### 데이터가 배포되는 순서

1. [update.yml](https://github.com/lwindowy/invest-dashboard/blob/main/.github/workflows/update.yml)이 매시 7분·37분, main 푸시 또는 수동 실행으로 시작한다. 예약 시각이 실제 갱신을 보장하지 않는다. 외부 호출 여부는 별도로 확인한다.
2. 운영 사이트의 이전 `data/dashboard.json`을 받아 이력을 이어 쓴다. 장기 재무·스크리너·지도 파일과 ai-results 결과도 활용한다. **이전 데이터 다운로드 실패를 fresh 실행으로 해결하지 않는다.** 포워드 PER, 일일 심사, #60 이후 주간 관측 기록이 초기화될 수 있다.
3. fetch_data.py가 site/data 아래 dashboard.json, history.json, financials.json, screener.json, map.json과 AI 입력을 생성한다. 그 뒤 공시·산업·공급사 등 후처리가 이어진다. #60은 공급사 처리 뒤, 연구 일지 전에 weekly_audit.py를 추가한다. 기본 수집만 돌리면 후처리 전체를 검증할 수 없다.
4. 화면 파일 버전을 갱신하고 GitHub Pages에 배포한다. 새 검토 후보 알림과 새 종목 회사 소개 요청은 별도 단계다. 생성된 site/data를 코드 브랜치에 커밋하지 않는다.
5. 종목 추가·삭제는 소유자 이슈 → watchlist.yml → scripts/watchlist.py → config/dashboard.json → 갱신 순서다. 이 자동화의 main 직접 커밋은 일반 코드 수정에 적용하지 않는다.

## 4. 기회 발굴에서 유지해야 할 판단 기준

아래 수치는 현재 코드의 탐색 기준이다. 사용자의 확정 매수 조건이나 검증된 수익률 기준으로 인용하지 않는다.

**산업 순환** · AI 반도체·메모리·네트워크 / AI 데이터센터·전력·냉각 / AI 소프트웨어·에이전트·보안 / 바이오·신약·플랫폼 / 양자컴퓨팅·양자통신 / 로봇·공장 자동화 / 우주·위성통신 / 자율주행·모빌리티 / 의료기기·진단·의료 AI / 차세대 발전·에너지 저장. 한국 날짜 기준 첫 정상 심사에서 하루 한 산업을 정한다. 같은 날 반복 갱신에는 기존 명단을 유지한다. 새 공시와 미검토 기업을 우선하며 산업 밖 기업으로 빈자리를 억지로 채우지 않는다. 목록 밖 탐색은 최대 3자리다.

**재무 심사** · [daily_review.py](https://github.com/lwindowy/invest-dashboard/blob/e87c12ee8328fda780b19030ba64f3ca7aeeb291/scripts/daily_review.py)의 core, decide, run을 함께 본다.

| 판정 | 구현된 조건 |
|---|---|
| 입력 | 당일 SEC 표본이 없으면 심사 중지. 결산 후 0~150일인 자료를 사용하고 동일 SIC·매출 태그, 결산일 차이 31일 이내인 타사 3곳 이상과 비교 |
| 성장 유형 | 허용 매출 태그, 전년 동기 매출 1천만 달러 이상, 매출 성장률 15% 이상, 직전 성장률 10% 이상, 영업이익 양수 및 영업이익률 개선 |
| 일반 정성 검토 | 성장 유형이면서 누적 영업현금흐름 양수, 유동비율 1.2 이상, 주식 수 증가율 10% 이하, 매출총이익률 하락 2%p 이내, 성장률이 비교군 중앙값보다 10%p 이상 높음 |
| 조건부 검토 | 재무 4개 중 미달 최대 1개, 성장 격차 −10%p 이상. 현금흐름이 0 이하면 유동비율 2 이상 필요 |
| 우선 보류 | 유동비율 0.9 미만, 주식 수 증가율 20% 초과, 매출총이익률 6%p 초과 하락 중 하나라도 해당. 필수 값·표본 부족은 통과시키지 않음 |

**최종 승인** · 재무 심사는 정성 검토 대기열을 만든다. scripts/research_reviews.json에 접수번호 acc, ticker, date, status=approved, reason, counter, valuation, invalidate, source, sector, bottleneck, edge가 필요하다. 조건부는 cause와 recovery도 쓴다. SEC 원문과 발행사, 산업 소속, 해당 주 날짜를 확인한다. 주당 중복 없는 0~3곳을 허용한다. #60 head의 검토 파일은 빈 배열이다. 승인 건수가 0이어도 수집 장애인지 정상인지 먼저 구분한다.

**근거의 한계** · 연차보고서 본문은 갱신당 최대 5곳을 처리한다. MiniLM은 관련 문장 탐색을 돕는다. 표·첨부 누락, 부정·가정 표현, 기업별 반복 언급을 고려한다. 정부 계약 약정액과 지급액, 회사 전체 설비투자와 제품별 매출, 특허 등록 당시 명의와 현재 권리를 구분한다. #59 특허 예시는 미국 8477817호 한 건이다. 커뮤니티·채용·연구·정책 신호는 검증 질문으로 사용한다.

## 5. PR #60을 검토하는 방법

### 무엇이 바뀌었나

- 새 일일 심사는 미국 중심으로 총 20곳 이내다. 네이버 증권에서 국내 9개 산업 17개 고정 표본 중 당일 산업에 해당하는 0~2곳의 확정 실적을 비교한다. 양자 산업 국내 표본은 없다. 국내 비교 건수만큼 미국 자리를 줄인다. 전년 동기 대비 매출 성장률, 영업이익률과 그 변화를 본다.
- 국내 비교는 회사 전체 실적만 다룬다. 최종 선정은 미국 SEC 대상에 한정한다. 주식 심사·검증에서 비트코인을 제외한다. 이 범위를 대시보드 전체의 자산 삭제로 확대하지 않는다.
- weekly_audit.py는 한국 시간 월요일을 주의 시작으로 삼는다. 정상 심사일을 days에 저장하고, 이번 주 discoveries 중 승인된 기업의 최초 관측일 seen을 picks에 남긴다. 승인일로 소급하지 않는다. 수집을 건너뛴 날은 관측 불가로 남긴다.

### 과거 검증 수치를 읽는 법

[replay_summary.json](https://github.com/lwindowy/invest-dashboard/blob/e87c12ee8328fda780b19030ba64f3ca7aeeb291/scripts/replay_summary.json)의 counts를 합산한 결과다. SEC 2016년 1분기~2026년 3분기 자료 43개, 평가 기준일 2026-12-14. 동일 회사가 여러 분기에 등장할 수 있다.

| 10-Q 재무 판정 | 건수 |
|---|---:|
| 매출 비교 불가 | 71,456 |
| 자료 부족 | 58,839 |
| 보류 | 33,669 |
| 조건부 검토 | 6,568 |
| 정성 검토 | 422 |
| **전체** | **170,954** |

위 수치는 재무 판정 함수의 재현 결과다. 당시 일일 20곳 제한, 산업 순환, 정성 승인과 주당 상한을 모두 적용한 실전 성과는 미산출이다. 1·3·5년 뒤 매출 두 배 여부는 주가 수익률과 별개다. 만기·결측·동일 기업 반복·합병·태그 변경을 함께 보고한다. 미국 8곳의 공시 16건은 사후 선정했으므로 적중률에서 제외한다. 과거 승인 기록이 없는 기간을 추측해 채우지 않는다.

재현이 필요하면 docs/opportunities.md의 18-7차를 먼저 읽는다. SEC 원본 ZIP → sec_extract.sh → financial_replay.py → audit_examples.py 순서다. 수정주가는 사후 평가에만 결합한다. industry_replay.py의 당시 공시 입력에는 이후 매출과 주가를 넣지 않는다. 생성 파일은 임시 경로에서 원본과 대조한다.

### 병합 전 확인표

- [ ] main에 같은 변경이 이미 들어갔는지, 현재 PR head가 문서 기준과 같은지 확인한다.
- [ ] 국내 비교 0·1·2건, 전년 자료 누락, 미국 표본 부족의 경우 총 20곳 이내인지 확인한다. 당일 재실행과 도중 배포에도 명단·탐색 슬롯을 확인한다.
- [ ] 미국 심사 중단, 같은 날 중복 실행, 일요일에서 월요일 전환, 같은 종목 재승인, 뒤늦게 입력한 승인을 테스트한다. seen이 처음 관측한 날짜로 남고 주당 3곳을 넘지 않아야 한다.
- [ ] 이전 dashboard.json과 #60의 새 데이터로 각각 화면을 연다. weeklyAudit·replay가 비어도 기존 화면이 동작해야 한다.
- [ ] 과거 사례와 실제 승인 기록이 서로 섞이지 않는지, 결측이 실패나 0으로 표시되지 않는지 확인한다.
- [ ] PR 설명에는 테스트 54개와 PC·모바일 확인이 기록돼 있다. 현 세션에서 재실행한 결과는 별도로 보고한다.

## 6. 예약 작업과 저장 위치

| 구분 | 과거 기록과 현재 확인 범위 |
|---|---|
| 뉴스 분류·회사 소개 | news_queue.json → 분류 및 한국어 제목 title_ko → ai-results/news_ai.json. profile_queue.json → 최대 2개 회사 → profiles.json |
| 브리핑 | data/brief.json을 읽고 알릴 내용이 있을 때만 통지. 사이트 수집과 독립 |
| 산업 연구 일지 | data/research_queue.json은 자동 생성. 분석 작성은 별도. ai-results의 sector-notes/YYYY-MM-DD.json을 검증해 최근 7일을 홈에 표시 |
| 후보 알림 | 새 승인 후 배포 성공 시 notify_review.py가 선택적으로 Telegram 발송. 과거에 보류한 일반 실시간 알림과 범위가 다름 |

ai-results의 커밋은 과거 결과만 보여 준다. 외부 작업의 활성 상태와 실행 여부는 별도 확인이 필요하다.

- 유지할 연결 지점은 config/ai_tasks/news_classify.md와 profile_update.md, news_ai.py 및 profiles.py의 check·merge 방식, 큐 파일명, data/ai/의 종목 파일, ai-results의 결과 형식과 kick 워크플로다.
- 일지는 date, sector, title, thesis, counter, next, cases만 사용한다. cases는 0~3건이고 ticker, fact, question, url을 포함한다. 날짜가 다르거나 수집이 중단되면 작성하지 않는다. 연구 일지 작성만으로 승인되지 않는다.
- 이 저장소는 공개 프로젝트로 취급한다. 보유 수량·계좌·유료 글·개인 기록·인증정보를 코드, 로그, PR, 테스트 자료에 넣지 않는다. 필요한 키는 사용자가 GitHub Secrets에 넣는다. 차단된 출처는 우회하지 않는다.

## 7. 다음 개발 순서

| 우선순위 | 근거 | 다음 결과물 |
|---|---|---|
| 1 | 현재 미병합 변경 | #60 리뷰 결과, 실패나 미검증 항목, 병합 전 수정 필요 여부. 병합은 사용자가 결정 |
| 2 | docs의 18-7-3 | DART 원문 접수일과 KRX 상장·폐지·코드 변경·수정주가 자료의 확보 가능성 조사. 거래정지와 폐지 대가도 확인. 먼저 표본 한 곳으로 시점 연결을 검증하는 방식을 제안 |
| 3 | 검증 공백에 대한 제안 | 당시 미국 상장·상폐 모집단, 승인 이력의 누락 범위, 결측 처리 규칙을 표로 정리. 과거 날짜를 가린 재심사와 실제 관측을 분리 |
| 4 | docs의 18-7-5 | 당시 전체 후보군에서 동일한 주당 3곳 제약을 적용해 추가 신호의 선별력을 비교. 분모·누락률·비교군과 평가 가능 기간 명시 |

18-7-4의 구체적 합의는 확인되지 않았다. 위 3순위는 후속 제안이며 해당 번호의 확정 사양으로 쓰지 않는다. 실시간 1년 성과는 최초 관측일부터 1년이 지나야 평가할 수 있다.

**기존 보류 목록** · Finnhub 미국 실시간 시세의 예전 브랜치, 과거 기사에 대한 news_ai.py check와 merge의 판정 차이, 한국어 제목의 실제 채움, TradingView 위젯, 엑셀·아이폰 CSV, 흔한 회사명 뉴스 오탐을 재확인한다. D램 현물가, 검색 중계 서버, 개인 기록 동기화, 유료 API 도입은 기존 문서만으로 착수하지 않는다. 이전 대화에서만 정했을 수 있는 종목 선호, 투자금, 목표 수익률, 개발 기한은 추정하지 않는다.

## 8. 개발·검증·인계 규칙

기존 인수인계 기준으로 변경할 파일과 이유를 짧게 설명하고 승인받은 범위에서 기능 하나씩 진행한다. 한국어 존댓말로 간결하게 보고한다. 작업 브랜치를 사용하고 요청 시 PR을 만든다. 사용자가 병합한 뒤 실제 배포를 확인한다. 같은 브랜치를 Claude와 동시에 수정하지 않는다.

**Codex Cloud용 기본 검사** · 저장소 루트, Bash 기준. README와 현재 워크플로의 런타임 버전을 우선 확인한다.

```bash
python -m pip install -r scripts/requirements.txt
PYTHONPATH=scripts python -m unittest discover -s tests
python scripts/thesis.py check
node --check site/app.js
git diff --check
```

**실데이터 확인** · 네트워크가 허용된 분리된 작업 환경에서만 실행한다. 이전 배포본을 임시 파일로 받아 사용한다. 다음은 기본 수집 및 미리보기용이며 배포나 알림을 실행하지 않는다.

```bash
(
  set -e
  export RUNNER_TEMP="$(mktemp -d)"
  curl -fsSL --retry 3 https://lwindowy.github.io/invest-dashboard/data/dashboard.json -o "$RUNNER_TEMP/prev.json"
  python scripts/fetch_data.py --prev "$RUNNER_TEMP/prev.json"
  # 전체 검증 시 현재 update.yml의 해당 후처리 단계를 순서대로 재현한다.
  python -m http.server 8765 --bind 127.0.0.1 --directory site
)
```

PC 1280px·휴대폰 390px에서 변경 화면과 기존 기능을 확인하고 스크린샷을 남긴다. iPad 확인은 추가 권장이다. 인터넷·브라우저·외부 서비스 제한으로 건너뛴 항목은 미검증으로 적는다. README.md의 기능 표·새 대화에서 이어가기·나중에 할 일과 CHANGELOG.md를 갱신한다. 작업 지침을 바꿀 때는 AGENTS.md와 CLAUDE.md를 함께 확인한다.

## 부록 | 근거와 변경 이력

저장소 지침, 주요 코드, 워크플로와 PR 설명을 대조했다. 실제 배포 상태와 테스트 결과는 작업 시점에 다시 확인한다.

아래는 GitHub에서 확인한 PR 제목과 원문 링크다. 번호가 비는 구간은 임의로 채우지 않았다. 닫힘 여부만으로 배포 성공을 판단하지 않는다.

- [#1](https://github.com/lwindowy/invest-dashboard/pull/1) 홈 탭과 30분 자동 갱신·배포 구성 추가
- [#2](https://github.com/lwindowy/invest-dashboard/pull/2) 거시경제 탭과 종목 탭 추가
- [#3](https://github.com/lwindowy/invest-dashboard/pull/3) 캘린더 탭, 부채 지표, 종목 추가·삭제 요청 추가
- [#4](https://github.com/lwindowy/invest-dashboard/pull/4) 배포 때 화면 파일 주소에 버전 붙이기
- [#5](https://github.com/lwindowy/invest-dashboard/pull/5) 포워드 PER, 지표 차트, 트레이딩뷰 자동 표시 추가
- [#6](https://github.com/lwindowy/invest-dashboard/pull/6) 지표 물음표 설명, 알림 계산, 브리핑 요약 추가
- [#7](https://github.com/lwindowy/invest-dashboard/pull/7) 신용등급, 한국은행 기준금리, 바로가기 링크 추가
- [#8](https://github.com/lwindowy/invest-dashboard/pull/8) 큰손·유동성 탭 추가 (COT, CTA 추정, 기술주 상대 강도, 연준 유동성)
- [#10](https://github.com/lwindowy/invest-dashboard/pull/10) 산업 탭 추가 (섹터 히트맵, 빅테크 설비투자), 테슬라 이름·등급 정리
- [#11](https://github.com/lwindowy/invest-dashboard/pull/11) SEC 공시 추가: 내부자 매매, 13F, 공시 목록
- [#13](https://github.com/lwindowy/invest-dashboard/pull/13) 새 대화에서 이어가기 정리와 CLAUDE.md 추가
- [#14](https://github.com/lwindowy/invest-dashboard/pull/14) 종목별 최근 뉴스 추가, AMD 신용등급 입력
- [#15](https://github.com/lwindowy/invest-dashboard/pull/15) FOMC 금리 확률 추가
- [#16](https://github.com/lwindowy/invest-dashboard/pull/16) 장기 재무(SEC)와 종목별 AI 분석용 파일 추가
- [#17](https://github.com/lwindowy/invest-dashboard/pull/17) 새로 추가한 종목의 SEC 자료를 당일 바로 받기
- [#18](https://github.com/lwindowy/invest-dashboard/pull/18) 아침 브리핑("오늘 바뀐 것")과 AI 뉴스 분류
- [#19](https://github.com/lwindowy/invest-dashboard/pull/19) 종목 카드(퀄리티 점수·밸류에이션 5년 위치·재무 표 보기)와 실적 캘린더
- [#20](https://github.com/lwindowy/invest-dashboard/pull/20) 장기 재무: 저장 형식이 바뀐 날에는 다시 받기
- [#21](https://github.com/lwindowy/invest-dashboard/pull/21) 가치 계산기, 조건 스크리너, 종목 맨 위 회사 소개
- [#22](https://github.com/lwindowy/invest-dashboard/pull/22) 투자 논리 점검판: 아이렌·로켓랩·코어위브
- [#23](https://github.com/lwindowy/invest-dashboard/pull/23) 내부자 클러스터와 여러 종목 비교 차트 (Phase 7)
- [#24](https://github.com/lwindowy/invest-dashboard/pull/24) CSV 받기: 장기 재무, 스크리너 결과, 비교 차트, 내부자 거래 (Phase 7 끝)
- [#25](https://github.com/lwindowy/invest-dashboard/pull/25) 산업 탭 개편(AI 밸류체인·우주·양자·전기차)과 Codex 인계 파일
- [#26](https://github.com/lwindowy/invest-dashboard/pull/26) 산업 묶음 종목을 ETF 상위 보유 종목 기준으로, 바이오텍·제약 묶음 추가
- [#27](https://github.com/lwindowy/invest-dashboard/pull/27) S&P 500 지도(산업 탭)와 IR 링크 채우기
- [#28](https://github.com/lwindowy/invest-dashboard/pull/28) 기록: D램 현물 가격 보류, cron-job.org로 30분 갱신 연결
- [#30](https://github.com/lwindowy/invest-dashboard/pull/30) 회사 소개: 종목 추가하면 바로 쓰고, 새 보고서는 비교해 달라진 부분만 고치기
- [#32](https://github.com/lwindowy/invest-dashboard/pull/32) Codex 인수인계 문서(HANDOFF.md) 추가
- [#33](https://github.com/lwindowy/invest-dashboard/pull/33) 종목별 뉴스 제목을 한국어로
- [#34](https://github.com/lwindowy/invest-dashboard/pull/34) 산업 탭에서 런던 상장 카자톰프롬(KAP) 미국 시세 조회 제외
- [#35](https://github.com/lwindowy/invest-dashboard/pull/35) 스크리너에 투자 기간·위험 필터와 기회 발굴 탭 추가
- [#36](https://github.com/lwindowy/invest-dashboard/pull/36) 기회 발굴 고도화 · 현금흐름, 동종 기업 가격 비교, 반론과 재점검
- [#37](https://github.com/lwindowy/invest-dashboard/pull/37) 기회 발굴 3차 · 업종별 병목과 수혜 조건, 빅테크 설비투자 연결
- [#38](https://github.com/lwindowy/invest-dashboard/pull/38) 기회 발굴 4차 · 주가에 필요한 EPS 성장률 역산과 PER 민감도
- [#39](https://github.com/lwindowy/invest-dashboard/pull/39) 기회 발굴 4.5차 · 관심 종목 선반영 시나리오와 EPS 추정 복기
- [#40](https://github.com/lwindowy/invest-dashboard/pull/40) 기회 발굴 5차 · 캘린더에 실적·사업 일정과 발표 후 주가 반응 연결
- [#41](https://github.com/lwindowy/invest-dashboard/pull/41) 기회 발굴 6차 · 투자 가설 기록, 분기 지표 비교와 재점검 알림
- [#42](https://github.com/lwindowy/invest-dashboard/pull/42) 기회 발굴 7차 · 시나리오 확률에 따른 기대수익률과 손익비 비교
- [#43](https://github.com/lwindowy/invest-dashboard/pull/43) 기회 발굴 8차 · S&P 500 새 후보 탐색과 공급망 테마 7개
- [#44](https://github.com/lwindowy/invest-dashboard/pull/44) 기회 발굴 9차 · 실적·공시·뉴스 리서치와 기기 내 AI 가설 검토
- [#45](https://github.com/lwindowy/invest-dashboard/pull/45) 기회 발굴 10차 · S&P 500 밖 미국 상장사에서 성장 가속과 실적 전환 탐색
- [#46](https://github.com/lwindowy/invest-dashboard/pull/46) 기회 발굴 11차 · 공시로 읽는 사업 구조와 산업별 경쟁력
- [#47](https://github.com/lwindowy/invest-dashboard/pull/47) 주간 홈 개편 · 다섯 카드와 초보자용 기업 사례
- [#48](https://github.com/lwindowy/invest-dashboard/pull/48) 매일 SEC 공시 20곳 재무 심사 · 정성 검토 대기열과 새 후보 알림
- [#49](https://github.com/lwindowy/invest-dashboard/pull/49) 15차 · 매일 선정한 기업의 연차보고서에서 AI로 사업·경쟁·위험 근거 탐색
- [#50](https://github.com/lwindowy/invest-dashboard/pull/50) 16차 · 세부 사업별 병목 가설과 경쟁 기업의 성장률·상대가격 비교
- [#51](https://github.com/lwindowy/invest-dashboard/pull/51) 17차 · 레딧 언급 변화와 Hacker News 댓글의 주요 논점 확인
- [#52](https://github.com/lwindowy/invest-dashboard/pull/52) 18차 · 미래 병목 검증과 기본 목록 밖 기업 자동 탐색
- [#53](https://github.com/lwindowy/invest-dashboard/pull/53) 산업 연구 일지 · 오늘의 분석 자료와 최근 7일 기록 자동 반영
- [#54](https://github.com/lwindowy/invest-dashboard/pull/54) 19차 · 기업 펀더멘털 공시 근거와 매출·영업이익률 변화
- [#55](https://github.com/lwindowy/invest-dashboard/pull/55) 18-1차 및 18-2차 기초 · 해외 산업 자료와 새로 늘어난 표현
- [#56](https://github.com/lwindowy/invest-dashboard/pull/56) 18-3차 · 산업 간 병목 가설, SEC 실적 발표, 채용과 검증 일정
- [#57](https://github.com/lwindowy/invest-dashboard/pull/57) 18-4차 · 미국 계약·보조금 지급 및 빅테크 투자 증감, 채용처 확대
- [#58](https://github.com/lwindowy/invest-dashboard/pull/58) 18-5차 · 새 병목 후보와 반대 근거 자동 대조
- [#59](https://github.com/lwindowy/invest-dashboard/pull/59) 18-6차 · 병목별 공급사와 생산·계약·특허 근거 확인
- [#60](https://github.com/lwindowy/invest-dashboard/pull/60) 18-7차 1~2단계 · 미국 중심 심사와 국내 실적 비교, 과거 공시 검증
