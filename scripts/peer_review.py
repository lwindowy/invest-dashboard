"""Research hypotheses only. Never promote a discovery or send a notification."""
import datetime as dt
import json
import re
from pathlib import Path
from statistics import median

# Study groups overlap in end markets. They are not necessarily direct competitors.
GROUPS = [
    [
        ("연산 가속기","NVDA AMD INTC","gpu|accelerator|processor","메모리와 연산 장치 사이의 데이터 이동 비용","고객의 자체 칩 채택으로 외부 가속기 주문이 감소"),
        ("고속 연결","MRVL CRDO ALAB AVGO MTSI","connectivity|interconnect|ethernet|optical|pcie","랙 사이의 전송 지연과 소비전력","서버당 연결 부품 매출이 두 분기 연속 감소"),
        ("공정 검사","KLAC ONTO CAMT FORM","inspection|test|metrology|probe","첨단 패키징 결함을 찾아내는 시간","고객의 첨단 패키징 증설에도 검사 장비 수주가 감소"),
        ("칩 설계 도구","CDNS SNPS","verification|design|eda","복잡한 칩의 설계 검증 시간","대형 고객의 계약 갱신률이 하락"),
    ],[
        ("열 관리","VRT JCI TT CARR MOD AAON","cooling|thermal|hvac|chiller","고밀도 랙 냉각 비용","냉각 매출이 늘어도 서비스 마진이 두 분기 연속 하락"),
        ("서버 시스템","DELL SMCI HPE","server|rack|cooling","고밀도 서버의 설치와 냉각 시간","서버 매출 증가에도 매출총이익률이 계속 하락"),
        ("데이터센터 임대","EQIX DLR","data cent|colocation","전력이 확보된 가동 공간 부족","신규 설비 가동 후에도 입주율이 하락"),
    ],[
        ("보안과 접근 제어","PANW OKTA CYBR ZS S FTNT NET","security|identity|access|threat","AI 에이전트 권한 관리 비용","기존 고객의 반복 매출이 감소"),
        ("시스템 관측","DDOG DT ESTC","observability|monitoring|logs","에이전트 오류의 추적 시간","사용량 증가에도 고객당 매출이 감소"),
    ],[
        ("유전자 편집","CRSP NTLA BEAM","editing|genomic|crispr","치료 후 장기 효과를 입증하는 부담","후속 임상에서 효과가 유지되지 않거나 급여 적용이 거절"),
        ("희귀질환 치료","BMRN RARE SRPT VRTX AGIO","rare|genetic|orphan|reimbursement","환자의 치료 접근 제약","허가 후에도 급여 환자 수가 두 분기 연속 정체"),
    ],[
        ("양자 연산","IONQ QBTS INFQ RGTI QUBT","quantum|qubit","유용한 계산 한 건당 비용","실증 고객의 유료 재계약이 늘지 않음"),
    ],[
        ("현장 자동화","ROK HON ABB EMR ATS","automation|control system|industrial","공장별 소프트웨어 재설치와 유지 비용","설치 대수 증가에도 서비스 매출이 감소"),
        ("현장 인식","ZBRA CGNX OUST","vision|sensor|imaging|lidar","작업 환경이 바뀔 때 재설정 비용","현장 도입 후 반복 주문이 감소"),
    ],[
        ("위성 데이터","PL BKSY SPIR","satellite|imagery|geospatial","위성 데이터의 분석 비용","영상 공급 증가에도 유료 데이터 계약 갱신액이 감소"),
        ("위성 통신","ASTS IRDM GSAT VSAT SATS TSAT","satellite|connectivity|broadband","위성망 유지 비용","가입자당 매출 감소와 교체 비용 상승이 동시 발생"),
    ],[
        ("차량용 거리 센서","LAZR INVZ OUST AEVA HSAI","lidar|sensor|autonomous","차량당 인식 장치 비용","완성차 채택 발표가 양산 주문으로 이어지지 않음"),
        ("주행 연산","MBLY NVDA QCOM AMBA NXPI","automotive|driving|adas","차량 내 실시간 판단 비용","주요 차종의 차세대 설계에서 제외"),
    ],[
        ("분자 진단","TEM GH NTRA EXAS","diagnostic|testing|genomic","검사 결과를 진료에 반영하는 시간","검사량 증가에도 건당 보험 수입이 감소"),
        ("당뇨 관리","DXCM ABT PODD TNDM","diabetes|glucose|insulin","환자의 지속적인 혈당 관리 부담","신규 환자 증가에도 소모품 반복 매출이 감소"),
    ],[
        ("전력 저장","FLNC TSLA EOSE STEM","storage|battery|batteries","저장 설비 수명 동안의 유지 비용","설치량 증가보다 보증 비용이 빠르게 증가"),
        ("태양광 전력 변환","ENPH SEDG","inverter|solar|storage","분산 전원의 변환 손실","출하량 증가에도 교체와 보증 비용으로 마진이 하락"),
    ],
]


def compare(row, group, facts, prices, day):
    name, symbols, pattern, need, counter = group
    ticker = row["ticker"]
    out = dict(group=name, need=need, counter=counter, peers=[])
    annual = row.get("annual") or {}
    excerpts = {x["kind"]:x["text"] for x in annual.get("evidence", [])}
    match = re.search(pattern, excerpts.get(0,""), re.I)
    out["term"] = match.group() if match else None
    out["edge"] = bool(re.search(r"\b(?:our (?:own )?(?:proprietary|patent|differentiated|advantage|expertise)|we (?:have an advantage|have developed (?:a )?(?:proprietary|differentiated)|hold patents))",excerpts.get(1,""),re.I))
    out["risk"] = bool(excerpts.get(2))
    own = facts.get(ticker)
    if not own or own["acc"] != row["acc"]:
        return out
    for t in symbols.split():
        r = facts.get(t)
        if not r or abs((dt.date.fromisoformat(r["end"])-dt.date.fromisoformat(own["end"])).days)>31:
            continue
        p = prices.get(t,{})
        ps = p.get("ps")
        if not (not p.get("stale") and ps and ps>0 and p.get("asof") and 0 <= (day-dt.date.fromisoformat(p["asof"])).days<=7):
            ps = None
        out["peers"].append(dict(t=t, growth=r["growth"], end=r["end"], ps=ps, date=p.get("asof") if ps else None))
    me = next((p for p in out["peers"] if p["t"]==ticker),None)
    if not me:
        return out
    others = [p for p in out["peers"] if p["t"]!=ticker]
    if others:
        out["gap"] = round(me["growth"]-median(p["growth"] for p in others),1)
    priced = [p for p in others if p["ps"] and p["date"]==me["date"]]
    if me["ps"] and len(priced)>=2:
        discount = 100*(1-me["ps"]/median(p["ps"] for p in priced))
        out["discount"] = round(discount,1)
        out["check"] = bool(match and out["edge"] and out["risk"] and discount>=20-1e-9
                            and me["growth"]>0 and me["growth"]>median(p["growth"] for p in priced)
                            and row.get("status") in ("정성 검토","조건부 검토"))
    return out


def build(data, universe, screen):
    state = data.get("dailyReview",{})
    if state.get("paused") or not state.get("results"):
        return
    day = dt.date.fromisoformat(state["date"])
    facts = {r["t"]:r for r in universe["rows"] if r["tag"] in ("Revenues","RevenueFromContractWithCustomerExcludingAssessedTax")
             and r["base"]>=10_000_000 and 0 <= (day-dt.date.fromisoformat(r["end"])).days<=150}
    prices = {r["ticker"]:r for r in screen.get("rows",[])}
    for t, quote in data.get("reviewPrices", {}).get("quotes", {}).items():
        if t in facts and quote.get("cik") == facts[t]["cik"] and not quote.get("stale") and quote.get("ps"):
            prices[t] = quote
    groups = {t:g for g in GROUPS[state["index"]] for t in g[1].split()}
    for row in state["results"]:
        group = groups.get(row["ticker"])
        if group:
            row["comparison"] = compare(row,group,facts,prices,day)
    state["bySector"][state["sector"]]["results"] = state["results"]


if __name__ == "__main__":
    folder = Path("site/data")
    path = folder/"dashboard.json"
    data = json.loads(path.read_text())
    screen = folder/"screener.json"
    build(data,json.loads((folder/"hidden.json").read_text()),json.loads(screen.read_text()) if screen.exists() else {})
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False))
    tmp.replace(path)
