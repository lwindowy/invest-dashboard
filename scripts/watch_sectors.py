"""Industry questions are hypotheses. Never present them as claims about an issuer."""

import re
from statistics import median

from filing_backup import period_gap
from review_prices import TARGETS, finite, positive
from watch_sources import is_cik, valid_date

# What creates demand, what can be defensible, what would invalidate it.
PLAYBOOK = {
    "compute": (
        "AI 연산·데이터센터",
        "전력 확보 → 장비 설치 → 고객 검수 → 청구 매출",
        "전력망 연결과 설치 시간을 줄여 가동률과 설비당 매출을 높일 수 있는지 봅니다.",
        "계약 금액만 늘고 가동·청구가 밀리거나 장비 교체보다 현금 회수가 늦으면 가설이 약해집니다.",
    ),
    "silicon": (
        "반도체·네트워크",
        "고객 설비투자 → 주문·재고 → 출하 → 매출총이익",
        "설계 채택과 소프트웨어 전환 비용이 단가 하락을 얼마나 늦추는지 확인합니다.",
        "재고가 매출보다 먼저 불어나거나 자체 설계 칩으로 주문이 옮겨가는지 봅니다.",
    ),
    "memory": (
        "메모리·저장장치",
        "고객 인증 → 계약 가격·출하량 → 수율 → 투자 회수",
        "고성능 메모리 인증과 수율 개선이 비트당 원가와 매출총이익에 반영되는지 봅니다.",
        "공급사 증설 후 재고가 쌓이고 가격과 투자 후 현금흐름이 함께 꺾이는지 확인합니다.",
    ),
    "launch": (
        "발사체·우주 시스템",
        "신규 수주 → 생산·시험 → 발사·인도 → 대금 회수",
        "발사와 위성 부품을 함께 공급해 납기와 단가를 지킬 수 있는지 확인합니다.",
        "시험 지연·계약 취소·고정가 계약의 원가 상승이 수주잔고의 현금화를 막는지 살핍니다.",
    ),
    "satellite": (
        "위성통신",
        "주파수 승인 → 위성 배치 → 커버리지 → 유료 가입·정산",
        "통신사 제휴가 실제 과금으로 이어지는지, 위성당 처리량과 가입자당 비용을 봅니다.",
        "배치 지연 또는 지상망·경쟁 위성망의 가격 인하로 추가 조달이 먼저 필요한지 봅니다.",
    ),
    "software": (
        "기업 소프트웨어",
        "시범 도입 → 본계약 → 갱신·추가 사용 → 청구·수금",
        "고객의 핵심 업무에 깊이 연결돼 갱신률과 기존 고객당 매출을 지킬 수 있는지 봅니다.",
        "장기 계약액과 달리 단기 이행액·사용량이 줄거나 선불금 없이 현금 창출이 꺾이는지 확인합니다.",
    ),
    "network": (
        "광고·온라인 플랫폼",
        "활성 사용자 → 체류·거래 → 사용자당 수익 → 영업현금",
        "이용자와 광고주가 함께 늘 때 고객 유치 비용이 낮아지는지 확인합니다.",
        "이용자 증가에도 단가가 하락하거나 외부 검색·앱 유통망 의존도가 커지는지 봅니다.",
    ),
    "device": (
        "전자기기·하드웨어",
        "제품 교체 수요 → 출하 → 설치 기반 → 서비스 수익",
        "기기와 서비스를 묶어 재구매율과 서비스 이익률을 지킬 수 있는지 봅니다.",
        "판매 채널 재고와 할인 증가, 플랫폼 수수료 규제의 영향을 점검합니다.",
    ),
    "auto": (
        "모빌리티",
        "주문 → 생산 → 인도·재고 → 판매 단가와 이익률",
        "공장 가동률과 부품 원가 개선이 가격 인하를 상쇄하는지 확인합니다.",
        "생산이 인도를 계속 앞서거나 판매 장려금과 보증비가 늘어나는지 봅니다.",
    ),
    "drug": (
        "바이오·신약",
        "임상 결과 → 승인 → 보험 적용 → 처방·로열티",
        "비교 약물 대비 효능·안전성, 특허 만료와 허가 범위를 봅니다.",
        "주요 임상 결과가 나오기 전 현금이 부족하거나 경쟁 치료가 먼저 승인되는지 확인합니다.",
    ),
    "medtech": (
        "의료기기·진단",
        "허가 → 병원 도입 → 검사·시술 → 소모품 매출",
        "누적 설치 대수와 장비당 사용량이 함께 늘어나는지 확인합니다.",
        "병원 채택 지연이나 보험 수가 하락이 장비 보조금과 서비스 비용을 키우는지 살핍니다.",
    ),
    "quantum": (
        "양자 기술",
        "성능 검증 → 유상 계약 → 고객 검수 → 반복 주문",
        "물리 큐비트 수와 논리 큐비트 성능을 구분하고 고객이 비용을 지불한 문제를 확인합니다.",
        "기술 시연이 유료 서비스로 이어지지 않거나 대형 일회성 계약에 매출이 집중되는지 봅니다.",
    ),
    "mining": (
        "광물·소재",
        "판매 계약 → 생산량·회수율 → 실현 가격 → 단위 현금 원가",
        "장기 구매 계약과 자체 정제 능력이 상품 가격 하락을 완충하는지 확인합니다.",
        "증설 지연·원광 품위 하락으로 출하보다 원가와 순차입이 빠르게 늘어나는지 봅니다.",
    ),
    "industrial": (
        "기계·산업재",
        "설비 주문 → 수주잔고 → 인도·검수 → 유지보수",
        "인증과 설치 기반이 부품 교체·정비의 반복 수익을 만드는지 확인합니다.",
        "취소 가능 수주가 늘거나 재공품과 외상매출이 납품보다 빠르게 증가하는지 봅니다.",
    ),
    "energy": (
        "전력·에너지",
        "허가·전력망 접속 → 장기 계약 → 준공 → 가동률·정산",
        "발전 원가와 장기 계약 단가의 차이가 차입비용 상승을 견디는지 봅니다.",
        "준공 지연, 발전 제한이나 원가 인상으로 증설 후에도 현금이 부족해지는지 확인합니다.",
    ),
    "finance": (
        "금융·보험",
        "조달 비용 → 대출·보험 가격 → 연체·손해율 → 자본 여력",
        "저비용 조달과 위험 선별 능력을 순이자마진·대손비용·지급여력으로 확인합니다.",
        "대손충당금 확대와 규제 자본 하락을 점검합니다. 일반 기업의 FCF·부채 배수를 적용하기 어렵습니다.",
    ),
    "reit": (
        "부동산·리츠",
        "신규 임대 → 점유율·갱신 임대료 → 순영업소득 → 배당 여력",
        "입지와 임대 만기 분산이 공실 증가와 이자비용을 완충하는지 봅니다.",
        "임대료 상승보다 차환 비용이 빠르게 늘어나는지 확인합니다. 감가상각을 반영한 순이익 해석에 유의합니다.",
    ),
    "retail": (
        "유통·소비재",
        "방문객·객단가 → 기존점 매출 → 재고 회전 → 점포당 현금",
        "판촉 없이 기존 고객이 재구매하는지와 신규 점포 투자 회수 기간을 확인합니다.",
        "점포 수가 늘어도 기존점 매출이 줄거나 재고 할인으로 마진이 낮아지는지 봅니다.",
    ),
    "transport": (
        "운송·물류",
        "수송 수요 → 적재율 → 운임 → 단위 원가",
        "노선 밀도와 물동량 증가로 단위 운송비를 낮추는지 봅니다.",
        "신규 공급과 연료비 증가가 운임·적재율을 동시에 압박하는지 확인합니다.",
    ),
    "aerospace": (
        "항공·방산",
        "예산·기종 채택 → 확정 계약 → 납품·검수 → 정비·교체",
        "신규 주문과 계약 잔액에서 실제로 예산이 배정된 몫, 설치 기반에서 나오는 정비 수익을 봅니다.",
        "부품 공급 지연과 고정가 계약의 원가 초과, 특정 고객의 예산 삭감을 확인합니다.",
    ),
    "services": (
        "기업 서비스·정보 제공",
        "신규 고객 → 계약 단가 → 갱신 → 청구·회수",
        "독점 데이터와 업무 연동이 고객의 해지율을 낮추고 단가를 높이는지 봅니다.",
        "인수 효과를 제외한 매출과 계약 갱신이 둔화하거나 외상매출 회수가 지연되는지 봅니다.",
    ),
    "media": (
        "미디어·디지털 콘텐츠",
        "신규 작품·서비스 → 이용 시간 → 유료 전환 → 결제·광고 수익",
        "콘텐츠 투자 대비 유료 고객 유지율과 광고 단가가 개선되는지 봅니다.",
        "활성 이용자는 늘어도 유료 전환이 멈추거나 제작비와 유통 수수료가 빠르게 늘어나는지 봅니다.",
    ),
    "carrier": (
        "통신 서비스",
        "망 투자 → 서비스 가능 지역 → 신규 가입 → 가입자당 수익",
        "해지율과 고객 유치 비용이 함께 낮아지고 기존 망을 활용한 수익이 늘어나는지 확인합니다.",
        "가입자 확대보다 보조금과 주파수·설비 지출이 빠르게 늘어나는지 봅니다.",
    ),
    "provider": (
        "병원·의료 서비스",
        "진료 수요 → 병상·인력 가동 → 수가·청구 → 보험금 회수",
        "환자 수와 건당 수익이 인건비보다 빠르게 늘고 청구 거절이 줄어드는지 확인합니다.",
        "보험 수가 인하, 인력 부족과 미수금 증가로 현금 회수가 늦어지는지 살핍니다.",
    ),
    "petroleum": (
        "석유·가스",
        "수요·재고 → 실현 판매 가격 → 생산·정제 비용 → 현금 회수",
        "낮은 생산 원가, 장기 판매 계약, 운송 능력이 가격 변동을 완충하는지 봅니다.",
        "가격 하락과 생산량 감소, 유지 투자 증가가 겹쳐 현금 창출력이 약해지는지 확인합니다.",
    ),
    "other": (
        "사업 구조 확인",
        "고객 주문 → 인도·사용 → 매출 인식 → 현금 회수",
        "같은 고객의 반복 구매와 단가, 경쟁사로 전환할 때 드는 비용을 확인합니다.",
        "공급이 늘면서 가격이 하락하거나 수금과 주당 성장이 전체 매출을 따라가지 못하는지 봅니다.",
    ),
}
# Identifiers, not ticker spelling, pin material exceptions to broad industry labels.
ISSUER = {
    1878848: "compute",
    1769628: "compute",
    1513845: "compute",
    1819994: "launch",
    1780312: "satellite",
    1181412: "satellite",
    1321655: "software",
    1341439: "software",
    1824920: "quantum",
    2007825: "quantum",
    1801368: "mining",
    1318605: "auto",
    1045810: "silicon",
    2488: "silicon",
    1730168: "silicon",
    320193: "device",
    723125: "memory",
    1713445: "network",
    1326801: "network",  # Meta
    1652044: "network",  # Alphabet
    1315098: "media",  # Roblox
    1065280: "media",  # Netflix
    40545: "aerospace",  # GE Aerospace
    704532: "silicon",  # Onto Innovation
}
TOPICS = {
    "AI 반도체·메모리·네트워크": "silicon",
    "AI 데이터센터·전력·냉각": "compute",
    "AI 소프트웨어·에이전트·보안": "software",
    "바이오·신약·플랫폼": "drug",
    "양자컴퓨팅·양자통신": "quantum",
    "로봇·공장 자동화": "industrial",
    "우주·위성통신": "launch",
    "자율주행·모빌리티": "auto",
    "의료기기·진단·의료 AI": "medtech",
    "차세대 발전·에너지 저장": "energy",
}
INDUSTRY = [
    (
        "finance",
        r"\bbanks?\b|insurance|credit services|capital markets|financial services|asset management|healthcare plans|medical service plans",
    ),
    ("reit", r"reit|real estate"),
    ("media", r"entertainment|video tape rental|electronic gaming|digital content|broadcasting"),
    ("network", r"advertising|internet content|interactive media"),
    ("carrier", r"telecom services|telephone communications|wireless telecommunications"),
    ("provider", r"healthcare facilities|medical care facilities|hospitals|medical services"),
    ("software", r"software|information technology services"),
    ("drug", r"biotechnolog|pharma|drug manufacturers"),
    ("medtech", r"diagnostic|medical devices|medical instruments|medical equipment|surgical"),
    ("silicon", r"semiconductor|communication equipment"),
    ("device", r"hardware|electronics"),
    ("auto", r"auto manuf|auto parts"),
    ("mining", r"mining|materials|gold|copper|aluminum|steel|metals"),
    ("transport", r"trucking|shipping|railroad|airlines?|freight"),
    ("petroleum", r"oil & gas|oil and gas|petroleum|crude oil"),
    ("aerospace", r"aerospace|aircraft|aeronautical|ordnance|defense"),
    ("services", r"business services|information services|consulting services"),
    ("industrial", r"industrial|machinery|electrical equipment|measuring & controlling|electrical components"),
    ("energy", r"utilities|\benergy\b|\belectric\b|power generation"),
    ("retail", r"consumer|retail|apparel|restaurant|discount stores"),
]


def classify(item, fund, row, topics):
    t = item["ticker"]
    if item.get("conflict"):
        return "other", "식별 대기"
    if item["market"] == "kr" and t in ("005930.KS", "000660.KS"):
        return "memory", "국내 주요 사업"
    if item.get("cik") in ISSUER:
        return ISSUER[item["cik"]], "공시 기업별 기준"
    feed = item.get("feed") or {}
    mapped = next(
        (
            key
            for industry in (fund.get("industry"), feed.get("industry"))
            if industry
            for key, pattern in INDUSTRY
            if re.search(pattern, industry, re.IGNORECASE)
        ),
        None,
    )
    sic = str(row.get("sic") or feed.get("sic") or "")
    if re.fullmatch(r"6[0-4][0-9]{2}", sic):
        return "finance", "공시 업종 코드"
    if sic == "6798":
        return "reit", "공시 업종 코드"
    theme = next((TOPICS[s["name"]] for s in topics if s["name"] in TOPICS), None)
    if mapped in ("finance", "reit"):
        return mapped, "업종 분류"
    if theme:
        return theme, "산업 목록"
    if mapped:
        return mapped, "업종 분류"
    if len(sic) == 4 and sic.isdigit():
        code = int(sic)
        for low, high, key in [
            (6000, 6499, "finance"),
            (6500, 6599, "reit"),
            (6700, 6799, "finance"),
            (1000, 1099, "mining"),
            (1300, 1399, "petroleum"),
            (2900, 2999, "petroleum"),
            (2830, 2839, "drug"),
            (3670, 3679, "silicon"),
            (3840, 3859, "medtech"),
            (7370, 7379, "software"),
            (7380, 7389, "services"),
            (7800, 7899, "media"),
            (8000, 8099, "provider"),
            (4800, 4829, "carrier"),
            (4830, 4849, "media"),
            (3480, 3489, "aerospace"),
            (3720, 3729, "aerospace"),
            (3812, 3812, "aerospace"),
            (3820, 3829, "industrial"),
            (4000, 4799, "transport"),
            (4900, 4999, "energy"),
            (5200, 5999, "retail"),
            (3500, 3599, "industrial"),
            (3600, 3699, "industrial"),
        ]:
            if low <= code <= high:
                return key, "공시 업종 코드"
    sector = fund.get("sector") or ""
    return next(
        ((key, "대분류") for key, pattern in INDUSTRY if re.search(pattern, sector, re.IGNORECASE)),
        ("other", "개별 확인 필요"),
    )


def growth_peers(item, row, picture, rows, today):
    """Dated operating comparison, independent of valuation peers and published candidates."""
    from company_research import CLOUD

    if (
        item.get("market") != "us"
        or not is_cik(item.get("cik"))
        or not picture.get("quarters")
        or any(picture.get(k) for k in ("aged", "blocked", "waiting", "mismatch", "newer"))
    ):
        return {}
    sic = str(row.get("sic") or (item.get("feed") or {}).get("sic") or "")
    last = picture["quarters"][-1]
    growth = last.get("growth")
    if not finite(growth):
        return {}
    if row.get("sic") and (item.get("feed") or {}).get("sic") not in (None, sic):
        return {}
    symbol = item["ticker"]
    group = TARGETS.get(symbol) or {}
    members = group.get("members") or {}
    kind = ISSUER.get(item["cik"])
    if CLOUD.get(symbol) == item["cik"]:
        label, members = "AI 클라우드 인프라", CLOUD
    elif members.get(symbol) == item["cik"]:
        label = group["name"]
    else:
        members = {}
        if (
            not re.fullmatch("[1-9][0-9]{3}", sic)
            or kind in ("compute", "quantum", "network")
            or kind == "satellite"
            and sic.startswith("73")
        ):
            return {}
        label = "SEC 업종 " + sic
    found = {}
    for t, p in sorted(rows.items()):
        cik = p.get("cik")
        if (
            t == item["ticker"]
            or cik == item["cik"]
            or not is_cik(cik)
            or (members.get(t) != cik if members else str(p.get("sic")) != sic)
            or p.get("scopeConflict")
            or not positive(p.get("base"))
            or not finite(p.get("sales"))
            or p["sales"] < 0
            or not finite(p.get("growth"))
            or abs(p["growth"] - 100 * (p["sales"] / p["base"] - 1)) > 0.02
            or not valid_date(p.get("end"), today, 150)
            or abs(period_gap(last["end"], p["end"])) > 45
        ):
            continue
        entry = dict(t=t, end=p["end"], growth=p["growth"], kind=p.get("kind", "sec"))
        if cik in found:
            old = found[cik]
            if old is None or (old["end"], old["growth"]) != (entry["end"], entry["growth"]):
                found[cik] = None
            continue
        found[cik] = entry
    peers = [p for p in found.values() if p]
    if not peers or not members and len(peers) < 3:
        return {}
    peers = sorted(peers, key=lambda p: (abs(rows[p["t"]]["sales"] - last["revenue"]), p["t"]))[:8]
    result = dict(
        label=label,
        curated=bool(members),
        me=growth,
        growing=sum(p["growth"] > 0 for p in peers),
        n=len(peers),
        peers=peers,
    )
    if len(peers) >= 3:
        med = round(median(p["growth"] for p in peers), 2)
        result.update(median=med, gap=round(growth - med, 2))
    return result


def peer_inputs(rows, items):
    """Supplement missing scan rows only from matching, dated US watch reports."""
    pool = dict(rows)
    for t, x in items.items():
        f = (x.get("report") or {}).get("financial") or {}
        if (
            t in rows
            or x.get("market") != "us"
            or x.get("interrupted")
            or f.get("currency") != "USD"
            or not f.get("quarters")
            or any(f.get(k) for k in ("aged", "blocked", "newer", "mismatch", "waiting"))
        ):
            continue
        q = f["quarters"][-1]
        prior = next((y for y in f["quarters"] if y["end"] == q.get("base")), None)
        if prior:
            pool[t] = dict(
                cik=x.get("cik"),
                sic=(x.get("feed") or {}).get("sic"),
                kind=f["kind"],
                end=q["end"],
                sales=q["revenue"],
                base=prior["revenue"],
                growth=q.get("growth"),
            )
    return pool


def industry(item, stock, data, row, today):
    t = item["ticker"]
    themes = [] if item.get("conflict") else [s for s in data.get("sectors", []) if t in s.get("pool", [])]
    key, source = classify(item, stock.get("fund") or {}, row, themes)
    name, chain, edge, stop = PLAYBOOK[key]
    if key == "finance" and str(row.get("sic") or (item.get("feed") or {}).get("sic")) in ("6321", "6324"):
        name = "건강보험·의료 보장"
        chain = "가입자 수 → 가입자당 보험료 → 의료비 지급률 → 지급여력"
        edge = "계약 갱신과 의료기관 협상으로 보험료 대비 의료비 지급 비율을 안정적으로 관리하는지 확인합니다."
        stop = "진료 이용이 늘거나 보험료 인상이 늦어져 손해율이 악화되는지 봅니다. 준비금 적립과 감독 규제도 점검합니다."
    result = dict(key=key, name=name, classification=source, chain=chain, edge=edge, stop=stop)
    group = next((s for s in themes if TOPICS.get(s["name"]) == key), None)
    if not group and key in ("satellite", "memory"):
        target = "launch" if key == "satellite" else "silicon"
        group = next((s for s in themes if TOPICS.get(s["name"]) == target), None)
    if not group:
        return result
    result.update(topic=group["name"], bottleneck=group.get("now"), next=group.get("next"))
    demand = data.get("sectorDemand") or {}
    topic = (demand.get("groups") or {}).get(group["name"]) or {}
    breadth = topic.get("breadth") or {}
    if (
        valid_date(demand.get("day"), today, 7)
        and valid_date(breadth.get("end"), today, 150)
        and breadth.get("n", 0) >= 3
    ):
        result["breadth"] = breadth
    if topic.get("test"):
        result["test"] = topic["test"]
    asset = next((x for x in group.get("firms", []) if x.get("t") == t), None)
    if asset and asset.get("url"):
        result["asset"] = asset
    return result
