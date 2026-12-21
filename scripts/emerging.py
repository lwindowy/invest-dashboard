"""Quarterly operating inflections. This exact function also runs on as-filed records."""
import math

SALES_TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues")
LABELS = {"turn": "영업흑자 전환", "narrow": "영업적자 축소", "leverage": "수익성 개선",
          "scale": "고성장 유지", "mix": "사업 전환"}


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def growth_rule(r):
    """Existing dashboard growth screen, shared with the as-filed replay."""
    return (not r.get("scopeConflict") and r.get("tag") in SALES_TAGS and r["base"] >= 10_000_000
            and r["growth"] >= 15 and r["prior"] is not None and r["prior"] >= 10
            and r["op"] is not None and r["old"] is not None
            and r["op"] > 0 and r["sales"] > 0 and r["op"]/r["sales"] > r["old"]/r["base"])


def signal(row):
    """Read only fields available in the original quarterly statement and preceding quarter.

    A prior period with negative earnings is deliberately eligible. This is a
    research queue, independent of approvals, prices and the company name.
    """
    sales, base, op, old, prior = (row.get(k) for k in ("sales", "base", "op", "old", "prior"))
    if (not all(map(finite, (sales, base, op, old))) or base < 10_000_000 or sales <= 0
            or row.get("scopeConflict") or row.get("tag") in ("partial", "combined")):
        return None
    growth = round(100 * (sales / base - 1), 2)
    margin = 100 * op / sales
    change = round(margin - 100 * old / base, 6)
    if growth >= 10 and op > 0 >= old and change >= 3:
        return "turn"
    if growth >= 15 and old < op <= 0 and margin >= -35 and change >= 5:
        return "narrow"
    if growth >= 10 and min(op, old) > 0 and change >= 2:
        if growth >= 20 or (finite(prior) and round(growth - prior, 2) >= 5):
            return "leverage"
    if growth >= 25 and margin >= 10 and change >= -2 and finite(prior) and prior >= 10:
        return "scale"
    return None


def strength(row, facts):
    """Test the evidence behind a signal. Missing observations cannot clear a test."""
    checks = [
        (row.get("prior"), lambda n: n >= 10, "직전 분기 성장 10% 이상"),
        (facts.get("liquidity"), lambda n: n >= 1.2, "유동비율 1.2배 이상"),
        (facts.get("liabilitiesPct"), lambda n: 0 <= n <= 80, "부채총계 / 자산 80% 이하"),
        (facts.get("perShare"), lambda n: n >= 10, "주당 매출 성장 10% 이상"),
        (facts.get("dilution"), lambda n: -100 < n <= 10, "기본 주식 증가 10% 이하"),
        (facts.get("cash"), lambda n: n > 0, "영업현금흐름 흑자"),
        (facts.get("fcf"), lambda n: n > 0, "잉여현금흐름 흑자"),
        (facts.get("sbcPct"), lambda n: 0 <= n <= 15, "주식보상 / 매출 15% 이하"),
    ]
    groups = dict(clear=[], fail=[], missing=[])
    for value, predicate, label in checks:
        key = "missing" if not finite(value) else "clear" if predicate(value) else "fail"
        groups[key].append(label)
    return groups


def capture_eligible(r):
    """Can both screens be judged at this first observation, before checking the outcome?"""
    return (not r.get("scopeConflict") and r.get("tag") in SALES_TAGS
            and all(finite(r.get(k)) for k in ("sales", "base", "op", "old", "prior", "growth"))
            and r["base"] >= 10_000_000 and r["sales"] > 0)
