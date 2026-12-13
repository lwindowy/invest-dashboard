"""Research prompts and exploratory matches, never automatic approvals."""
import datetime as dt
import re

# Buyer, long-term test, policy question, persistence test, disconfirmation,
# filing vocabulary, narrow SIC codes, name clue.
PLANS = [
    ("클라우드 사업자와 서버 설계사","추론량이 늘수록 칩 자체보다 연결 속도가 처리량을 제한할까?",
     "수출 규제가 고객의 자체 설계를 앞당기는가?","차세대 서버에서도 같은 연결 규격과 부품을 다시 채택하는지 확인",
     "전송량이 늘어도 서버당 연결 부품 매출이 감소","interconnect|timing|clocking|bandwidth|latency|connectivity|ethernet",
     "3674 3576","semiconductor|photonics|silicon labs?"),
    ("데이터센터 운영사","랙당 전력이 커지면서 냉각 방식 전환이 필수가 될까?",
     "전력 인입과 용수 허가가 실제 가동을 늦추는가?","신규 센터 가동 후 유지 계약이 연장되는지 확인",
     "랙 밀도가 올라가도 냉각 장비 단가와 서비스 매출이 함께 하락","cooling|thermal|chiller|heat removal|power density",
     "3585 3613","data center|datacenter|cooling|thermal management"),
    ("기업 보안 책임자와 IT 구매팀","AI에 맡기는 업무가 늘면 권한 관리에 별도 예산이 생길까?",
     "감사 기록 보관 의무가 구매 조건에 포함되는가?","기본 기능으로 묶인 뒤에도 보안 제품을 별도 갱신하는지 확인",
     "사용자는 늘지만 유료 보안 계약은 감소","identity|authorization|access control|audit log|permissions",
     "","cybersecurity|cyber security|artificial intelligence|\\bai[, .]|security software"),
    ("보험자와 처방 의료기관","허가된 약이 실제 보험 적용과 장기 처방으로 이어질까?",
     "급여 기준이 대상 환자 수를 제한하는가?","출시 후 보험 적용 환자와 재처방 비율을 분기별 비교",
     "급여 확대 이후에도 순매출과 반복 처방이 정체","reimbursement|payer|formulary|coverage|prescriptions",
     "2834 2836","therapeutics|biopharma|pharmaceutical"),
    ("연구기관과 기업 연산 구매팀","오류 보정 비용까지 포함해 기존 연산보다 유리한 작업이 생길까?",
     "정부 실증 예산이 반복 구매로 전환되는가?","다음 장비에서도 고객이 유료 작업을 반복하는지 확인",
     "장비 규모가 커져도 유효 작업당 비용이 상승","error correction|quantum networking|logical qubit|quantum error",
     "","quantum computing|quantum technologies|quantum systems"),
    ("공장 운영사와 물류센터","다른 공정에도 재사용할 수 있어 도입 시간이 짧아질까?",
     "안전 인증이 추가 현장 설치의 제약인가?","두 번째 공장 설치 기간과 유지보수 계약 갱신을 비교",
     "설치 대수 증가에도 현장별 개발 비용이 줄지 않음","maintenance|deployment|integration|downtime",
     "","robotics|automation|machine vision"),
    ("위성망 운영사와 영상 구매자","위성 교체 비용을 반복 구독료로 충당할 수 있을까?",
     "주파수와 운영 허가가 증설 일정을 제한하는가?","위성 교체 주기와 데이터 계약 기간을 비교",
     "위성 교체 비용 증가율이 반복 매출 증가율을 추월","replenishment|replacement satellites|imagery|data subscription",
     "","satellite|space systems|spaceflight|space exploration|firefly aerospace"),
    ("완성차 업체와 차량 운영사","운행 지역 확대 시 차량당 운영비가 줄어들까?",
     "도시별 무인 운행 허가를 다시 받아야 하는가?","신규 도시에서도 주행 거리당 비용이 내려가는지 확인",
     "운행 거리 증가에도 원격 개입 빈도와 보험료가 상승","operating permit|autonomous driving|fleet operations|remote assistance",
     "3714","autonomous|lidar|electric vehicles"),
    ("병원 구매팀과 보험자","검사가 병원 업무에 정착해 반복 청구될까?",
     "진단 수가와 의료기기 허가가 모두 확보됐는가?","병원별 검사량과 실제 보험 지급액을 함께 비교",
     "도입 병원이 늘어도 병원당 유료 검사량이 감소","reimbursement|workflow|clinical integration|insurance coverage",
     "3845 3841","diagnostics|medical devices|medical imaging"),
    ("전력회사와 전력망 운영사","교체비까지 포함한 저장 전력 단가가 낮아질까?",
     "계통 연결 승인과 용량 보상이 경제성을 바꾸는가?","보증 기간과 실제 열화율 및 교체 충당금을 비교",
     "설치량보다 보증 수리 비용이 빠르게 증가","degradation|cycle life|warranty|energy storage|battery life",
     "","battery systems|energy storage|fuel cell|solar technologies"),
]


def expand(sectors, universe, state, today):
    known = {t for s in sectors for t in s["pool"]}
    for index, (s, plan) in enumerate(zip(sectors, PLANS)):
        buyer, thesis, policy, duration, invalid, terms, codes, clue = plan
        s["radar"] = dict(buyer=buyer, thesis=thesis, policy=policy, duration=duration,
                          invalid=invalid, terms=terms, capex=index in (0,1))
        history = state.get("history",{}).get(s["name"],{})
        matches = {}
        for r in universe.get("rows",[]):
            t = r["t"]
            if t in known or not 0 <= (today-dt.date.fromisoformat(r["end"])).days <= 150:
                continue
            sic = universe.get("sic",{}).get(str(r["cik"]))
            name = r.get("name","")
            term = re.search(clue,name,re.I)
            if index == 2 and sic not in ("7370","7372","7373","7374","7379"):
                continue
            if term or sic in codes.split():
                matches[t] = dict(name=name, reason="회사명 단서" if term else "SEC 업종 "+sic)
        s["extra"] = matches
        s["pool"].extend(sorted(matches,key=lambda t: (history.get(t,{}).get("day",""),
                                                       matches[t]["reason"].startswith("SEC"), t)))
