"""Dated, market-wide demand evidence. No named firms or forecast fields.

The broad industry of a potential buyer is a research hypothesis. It is
not an order, a named customer or a reason to add points to a security.
SIC prefixes are fixed before the outcome comparison. There can be at
most one buyer cohort per industry code.
"""

from collections import Counter, defaultdict
from datetime import date
from statistics import median

from market_basis import change, consecutive, divide, keep, total
from review_prices import finite, positive, recent

# buyer codes / potential supplier codes / measure / buyer / supplier.
# Services paid for frequently use turnover. Equipment uses capital outlays.
LINKS = {
    "grid": (
        ("491", "493"),
        ("361", "362", "162", "1731"),
        "capex",
        "전력·복합 공익기업",
        "배전·동력 장비와 전기 공사",
    ),
    "compute": (
        ("7370", "7372", "7374"),
        ("357", "367"),
        "capex",
        "정보 처리·소프트웨어",
        "컴퓨터·네트워크 기기와 전자 부품",
    ),
    "fab": (("3674",), ("355", "3825"), "capex", "반도체", "특수 산업 장비와 전기 계측기"),
    "network": (
        ("481", "482", "484", "489"),
        ("366", "3357"),
        "capex",
        "통신·케이블 서비스",
        "통신 장비와 전선",
    ),
    "oil": (("131", "132", "291"), ("138", "3533"), "capex", "석유·가스 생산과 정유", "유전 서비스와 장비"),
    "mining": (("10", "12", "14"), ("3531", "3532"), "capex", "금속·비금속 광업과 석탄", "건설·채굴 장비"),
    "air": (("451", "452"), ("372",), "capex", "항공 운송", "항공기·엔진·부품"),
    "freight": (
        ("40", "421"),
        ("3713", "3715", "374"),
        "capex",
        "철도와 도로 화물",
        "화물차·트레일러·철도 차량",
    ),
    "health": (
        ("806", "807", "809"),
        ("384", "385", "3826"),
        "capex",
        "병원·검사·기타 의료 서비스",
        "의료기기와 분석 장비",
    ),
    "auto": (("3711",), ("3714", "301"), "sales", "완성차", "자동차 부품과 타이어"),
    "housing": (("15",), ("24", "32", "343", "503"), "sales", "건축·주택 개발", "목재·건축 자재와 설비"),
    "food": (("54", "58"), ("01", "02", "20", "514"), "sales", "식품 소매·외식", "농축산물·식품 제조와 도매"),
    "stores": (
        ("53", "56", "59"),
        ("22", "23", "25", "39"),
        "sales",
        "종합·의류·기타 소매",
        "의류·가구·생활용품",
    ),
    "shipping": (("50", "51", "59"), ("42", "47"), "sales", "도매와 기타 소매", "화물 운송·물류 지원"),
}

MINIMUM = 5
THRESHOLD = 10


def connected(sic):
    keys = [k for k, (_, out, _, _, _) in LINKS.items() if sic.startswith(out)]
    if len(keys) > 1:
        raise ValueError("supplier categories overlap")
    return keys[0] if keys else None


def accounts(qs):
    # No annualization of a single quarter. Make sure the two adjacent
    # trailing years are continuous and on the same report basis.
    qs = qs[-8:]
    if len(qs) != 8 or not consecutive(qs):
        return {}
    return keep(capexBase=total(qs[:4], "capex"), salesBase=total(qs[:4], "revenue"))


def pair(row, field):
    value = row.get(field)
    if field == "net":
        base = row.get("prevNet")
    else:
        base = row.get(field + "Base")
    if not finite(value) or not positive(base):
        return None
    if field == "capex" and (value < 0 or base < 1_000_000):
        return None
    if field == "sales" and (value <= 0 or base < 40_000_000):
        return None
    if field == "net" and row.get("equity", 0) < 25_000_000:
        return None
    rate = change(value, base)
    if finite(rate):
        return dict(
            cik=row["cik"],
            t=row["t"],
            acc=row["acc"],
            end=row["end"],
            filed=row["filed"],
            now=value,
            prior=base,
            growth=rate,
        )


def pool(rows, field):
    return [(row["cik"], pair(row, field)) for row in rows]


def summarize(input_rows, exclude=None, *, examples=False):
    sample = [item for cik, item in input_rows if cik != exclude]
    kept = [x for x in sample if x]
    n = len(kept)
    result = dict(total=len(sample), n=n, phase="insufficient")
    if n < MINIMUM or n * 3 < len(sample):
        return result
    rates = [x["growth"] for x in kept]
    mid = round(median(rates), 3)
    growing = sum(x > 0 for x in rates)
    expanding = mid >= THRESHOLD and growing * 5 >= n * 3
    fading = mid < 0 and growing * 5 <= n * 2
    result.update(
        growing=growing, median=mid, phase="expanding" if expanding else "fading" if fading else "mixed"
    )
    if examples:
        current = sum(x["now"] for x in kept)
        old = sum(x["prior"] for x in kept)
        result.update(
            first=min(x["end"] for x in kept),
            last=max(x["end"] for x in kept),
            amount=current,
            prior=old,
            largest=divide(max(x["prior"] for x in kept), old),
            overall=change(current, old),
            members=sorted(kept, key=lambda x: (-x["prior"], x["cik"])),
        )
    return result


def accepted(r, day):
    return (
        recent(r.get("end"), day, 150)
        and recent(r.get("filed"), day, 150)
        and r["filed"] >= r["end"]
        and not r.get("discrepancy")
        and not r.get("partial")
        and r.get("reason") != "notice"
        and not set(r.get("attention", ())) & {"1.03", "4.02"}
        and r.get("sic") not in {"6770", "6199", "6792", "6795", "6799"}
    )


def compare(observations, asof, *, examples=False):
    """Include valid reporters with no observed price among the buyers.

    A supplier never enters its own comparison group. No average allocation
    of an industry's capital budget to any individual firm is implied.
    """
    date_of = date.fromisoformat(asof)
    ids = Counter(r["cik"] for r in observations)
    used = [r for r in observations if ids[r["cik"]] == 1 and accepted(r, date_of)]
    members = defaultdict(list)
    for row in used:
        members[row["family"], row["sic"][:2]].append(row)
    groups = {k: pool(v, "net" if k[0] == "finance" else "sales") for k, v in members.items()}
    chains = {}
    for key, (buyers, suppliers, field, source, target) in LINKS.items():
        buyers_only = [x for x in used if x["family"] == "business" and x["sic"].startswith(buyers)]
        if any(r["sic"].startswith(suppliers) for r in buyers_only):
            raise ValueError("circular buyer cohort")
        chains[key] = dict(
            sic=list(buyers),
            supplierCodes=list(suppliers),
            field=field,
            source=source,
            target=target,
            **summarize(pool(buyers_only, field), examples=examples),
        )
    for row in observations:
        kind = row["family"]
        sic = row["sic"]
        if kind not in ("business", "finance") or not accepted(row, date_of) or ids[row["cik"]] != 1:
            continue
        same = summarize(groups[kind, sic[:2]], row["cik"])
        channel = connected(sic) if kind == "business" else None
        pulse = dict(peers=same)
        if channel:
            driver = chains[channel]
            pulse.update(driver=channel, phase=driver["phase"])
            if not row.get("wait") and finite(row.get("annual")) and row["annual"] < THRESHOLD:
                pulse["slower"] = True
        row["pulse"] = pulse
    return chains
