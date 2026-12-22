"""Four independent research questions, only the first asserts a valuation discount.

No tickers, issuer identities, or outcomes are inputs to the thresholds.
All guards are evaluated on the same snapshot as the displayed multiples.
"""

from datetime import date

import market_screen
from market_basis import divide
from review_prices import finite, positive, recent
from watch_sources import ACC

LANES = ("value", "early", "turn", "supply")
# Finance follows profit and capital instead of sales. If a filing was
# normalized on the other basis, hold it rather than comparing incompatible rates.
FINANCIAL = frozenset(
    "bank banks regional savings capital life casualty specialins insurance reinsurance lending mortgage".split()
)
FINANCIAL_MIXED = frozenset("asset exchange findata fintech payments broker".split())
FUNDING_RISKS = {"funding", "debt", "dilution", "stock", "sbc", "thin", "base"}
SUPPLY_RISKS = FUNDING_RISKS | {"margin", "earnings", "owner"}


def blocker(r, business, peer):
    ident = business["id"]
    if why := r.get("wait"):
        return why
    if set(r.get("attention", ())) & {"1.03", "4.02"} or r.get("reason") == "notice":
        return "notice"
    if r.get("discrepancy"):
        return "discrepancy"
    if r.get("partial"):
        return "partial"
    if ident.startswith("reit") or r.get("family") == "reit":
        return "reit"
    # A known industry with unknown product mix can still be evaluated
    # on its own growth and cash flow. Never pool it for price comparison.
    if peer == "-" and ident in {"unresolved", "excluded", "treasury", "holding", "conglomerate"}:
        return "unclear"
    if r["family"] == "finance" and ident not in FINANCIAL | FINANCIAL_MIXED:
        return "basis"
    if r["family"] == "business" and ident in FINANCIAL:
        return "basis"
    if r["sic"] in {"6199", "6799", "6792", "6795"} and business["source"] not in {"revenue", "profile"}:
        return "unclear"


def contract(r, on):
    """Remaining performance obligations, not a backlog or a capacity measure."""
    item = r.get("evidence", {}).get("order", {})
    if not (
        r["family"] == "business"
        and positive(r.get("sales"))
        and positive(item.get("now"))
        and finite(item.get("rate"))
        and isinstance(item.get("acc"), str)
        and ACC.fullmatch(item["acc"])
        and recent(item.get("end"), on, 210)
        and recent(item.get("filed"), on, 210)
        and item["end"] <= item["filed"]
        and (item["end"] != r["end"] or item["acc"] == r["acc"])
        and recent(item["end"], date.fromisoformat(r["end"]), 105)
        and recent(item.get("previous"), date.fromisoformat(item["end"]), 375)
        and not recent(item["previous"], date.fromisoformat(item["end"]), 354)
    ):
        return {}
    result = dict(rate=item["rate"], share=divide(item["now"], r["sales"]), end=item["end"])
    if finite(item.get("growth")):
        result["lead"] = round(item["rate"] - item["growth"], 2)
    return result


def safety(r, flags, *, loss=False):
    """Use debt maturities where available. Do not count new financing."""
    if r["family"] == "finance":
        return True
    if flags & FUNDING_RISKS or not finite(r.get("fcf")) or not finite(r.get("liabilities")):
        return False
    if r["liabilities"] >= 90 or r.get("funding", {}).get("base", 0) < 0:
        return False
    if r["fcf"] < 0:
        months = r.get("funding", {}).get("months", r.get("runway"))
        if not finite(months) or months < 18:
            return False
    if loss or r["fcf"] < 0:
        return positive(r.get("cash")) and r.get("liquidity", 0) >= 1 and r["liabilities"] < 80
    return True


def quality(r, result):
    if result.get("status") != "candidate":
        return result["reason"]
    if not safety(r, set(result["flags"])):
        return "balance"
    if r.get("annual", 0) <= 0 or r.get("up", 0) < 3:
        return "duration"
    if r["family"] == "finance":
        # Profit growth coming solely from a low base should not put most
        # regional banks at the top at once. Keep the actual universe visible.
        p = result["peer"]
        if not positive(p.get("roe")) or not positive(p.get("pb")):
            return "financialPeers"
        if (
            r["bookGrowth"] < 5
            or r["roe"] < max(10, p["roe"])
            or r["capitalRatio"] < 6
            or r["capitalShift"] < -1.5
            or result["gaps"].get("pb", 1000) > 10
        ):
            return "financialQuality"
    else:
        if not positive(r.get("conversion")) or r["conversion"] < 60:
            return "cash"
        if result["model"].get("peak") and (r.get("prevNet", 0) <= 0 or r.get("previousCash", 0) <= 0):
            return "cycle"
    return "pass"


def demand_basis(r, order, expansion):
    """A broad alternative to RPO for businesses without long-term contracts.

    Four quarters of realized sales and growing positive free cash flow
    are evidence of realized demand only, not a leading order indicator.
    """
    if order.get("rate", 0) >= 15 and order.get("share", 0) >= 10:
        return "order"
    if (
        r.get("up") == 4
        and r.get("annual", 0) >= 20
        and positive(r.get("previousCash"))
        and r.get("fcf", 0) > r["previousCash"]
    ):
        return "repeat"
    if expansion:
        return "buyer"


def rising(r, flags, basis):
    if r["family"] != "business":
        return "nonOperating"
    if r["cap"] > 10_000_000_000:
        return "sizeLimit"
    if r["growth"] < 25 or r["prior"] < 15 or r["perShare"] < 15:
        return "fast"
    if not safety(r, flags, loss=r["net"] <= 0) or "margin" in flags:
        return "balance"
    if r.get("improvement", -100) < 0 or r.get("opMargin", -100) < -20:
        return "progress"
    if not basis:
        return "demand"
    return "pass"


def turnaround(r, flags):
    if r["family"] != "business":
        return "nonOperating"
    if r["net"] > 0:
        return "profitable"
    if r["growth"] < 10 or r["prior"] <= 0 or r["perShare"] < 5:
        return "trend"
    if r.get("opMargin", -100) < -10 or r.get("improvement", 0) < 5:
        return "nearProfit"
    if not finite(r.get("netMargin")) or not finite(r.get("prevMargin")) or r["netMargin"] <= r["prevMargin"]:
        return "lossTrend"
    if not safety(r, flags, loss=True):
        return "balance"
    if r["fcf"] <= 0 and (not finite(r.get("previousCash")) or r["fcf"] <= r["previousCash"]):
        return "cashTrend"
    return "pass"


def supply(r, flags, order, demand):
    """A bottleneck hypothesis requires more than an expanding customer industry.

    Check for disclosed unfulfilled work outpacing revenue and actual margin
    retention as well. Neither implies a supply shortage or a named customer.
    """
    if r["family"] != "business":
        return "nonOperating"
    if not demand:
        return "noBuyer"
    if demand["phase"] == "insufficient":
        return "buyerSample"
    if demand["phase"] != "expanding":
        return "downstream"
    if not order:
        return "contracts"
    if order["rate"] < 15 or order["share"] < 10 or order.get("lead", 0) < 5:
        return "orderLead"
    if (
        r["growth"] < 10
        or r["prior"] <= 0
        or r["perShare"] < 5
        or not positive(r.get("opMargin"))
        or r.get("improvement", -100) < 0
    ):
        return "capture"
    if flags & SUPPLY_RISKS or not safety(r, flags) or not positive(r.get("fcf")):
        return "balance"
    return "pass"


def assess(r, business, peers, demand, day):
    """A small group may provide context, never a relative valuation."""
    flags = set(market_screen.issues(r, {}))
    why = "peers" if business.get("pool") else "unclear"
    if business.get("pool") and len(peers) >= market_screen.MIN_PEERS:
        pool = market_screen.basis_peers(peers, business["pool"])
        result = market_screen.evaluate(r, pool, business_line=True)
        why = quality(r, result)
        if why == "pass":
            metric = market_screen.discount_basis(result["gaps"], r["family"] == "finance")
            business.update(priceMetric=metric, priceGap=result["gaps"][metric])
        for k in ("peer", "score", "coverage", "marks", "gaps", "model", "tags", "flags"):
            business[k] = result[k]
    else:
        business["flags"] = sorted(flags)
    order = contract(r, day)
    if order:
        business["contract"] = order
    expansion = demand.get("phase") == "expanding"
    basis = demand_basis(r, order, expansion) if r["family"] == "business" else None
    if basis:
        business["demand"] = basis
    reasons = dict(
        value=why,
        early=rising(r, flags, basis),
        turn=turnaround(r, flags),
        supply=supply(r, flags, order, demand),
    )
    business["checks"] = reasons
    business["lanes"] = [key for key in LANES if reasons[key] == "pass"]
