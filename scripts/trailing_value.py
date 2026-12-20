"""Pure, dated comparisons shared by the live scan and the frozen historical panel."""
from datetime import date
from statistics import median

from emerging import finite


def positive(x):
    return finite(x) and x > 0


def difference(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def relative(row, peers, rows):
    """Use either a common trailing window or no comparison. Keep vendor ratios separate."""
    ttm = row.get("book", {}).get("ttm", {})
    if not positive(ttm.get("ps")) or not ttm.get("asof") or row.get("scopeConflict"):
        return {}
    members, issuers = {}, {row["cik"]}
    for p in peers:
        other = rows.get(p) or {}
        if (not other or other["cik"] in issuers or other.get("scopeConflict")
                or difference(row["end"], other["end"]) > 31):
            continue
        other_ttm = other.get("book", {}).get("ttm") or {}
        if other_ttm.get("asof") != ttm["asof"] or not positive(other_ttm.get("ps")):
            continue
        issuers.add(other["cik"])
        members[p] = other_ttm
    if len(members) < 3:
        return {}
    result = compare(ttm, members)
    # A second view asks whether loss-making peers explain the apparent discount.
    # Keep the same minimum and original pool, including all omitted or thin cases.
    profitable = {k: x for k, x in members.items() if positive(x.get("margin")) and positive(x.get("cashYield"))}
    result["profitable"] = compare(ttm, profitable)
    return result


def compare(ttm, members):
    result = dict(peers=list(members))
    for k in ("ps", "cashYield", "ownerYield", "pe"):
        test = positive if k in ("ps", "pe") else finite
        values = [x[k] for x in members.values() if test(x.get(k))]
        if len(values) < 3 or not test(ttm.get(k)):
            continue
        mid = median(values)
        gap = (100 * (1 - ttm[k] / mid)) if k in ("ps", "pe") else ttm[k] - mid
        result[k] = dict(count=len(values), median=round(mid, 3), gap=round(gap, 3))
        if len(values) > 3:
            gaps = []
            for i in range(len(values)):
                base = median(values[:i] + values[i+1:])
                gaps.append(100 * (1 - ttm[k] / base) if k in ("ps", "pe") else ttm[k] - base)
            result[k].update(low=round(min(gaps), 3), high=round(max(gaps), 3))
    return result


def price_checks(cash, comparison):
    """Distinguish a complete negative from a missing price, flow or comparison."""
    items = (
        (cash.get("margin"), positive, "최근 4분기 영업흑자"),
        (cash.get("cashYield"), positive, "FCF 수익률 양수"),
        (cash.get("ownerYield"), positive, "주식보상 차감 후 FCF 수익률 양수"),
        (comparison.get("ps", {}).get("gap"), lambda x: x >= 20, "공시 매출 배수 20% 이상 할인"),
        (comparison.get("cashYield", {}).get("gap"), lambda x: x >= 0, "FCF 수익률이 비교 중앙값 이상"),
    )
    results = dict(clear=[], missing=[], fail=[])
    for x, predicate, label in items:
        status = "missing" if not finite(x) else "clear" if predicate(x) else "fail"
        results[status].append(label)
    return results


def value_clue(signal, quality_count, cash, comparison):
    """A price clue from reported trailing data independent of the forecast-based screen."""
    if not signal or quality_count != 8 or len(price_checks(cash, comparison)["clear"]) != 5:
        return None
    ps, flow = comparison["ps"], comparison["cashYield"]
    if "low" not in ps or "low" not in flow:
        return "small"
    return "stable" if ps["low"] >= 20 and flow["low"] >= 0 else "sensitive"
