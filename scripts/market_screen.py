"""Versioned market research rules. No security names, model fitting, or future returns.

Both live and historical calls receive ONE point-in-time cross section.
Management, supply, news and other less available evidence may block or
qualify live review. They cannot promote an issuer into a backtested screen.
"""

from collections import Counter, defaultdict
from datetime import date
from statistics import median

from industry_scan import industry
from market_basis import change, diff, divide, keep, mid, priced
from return_bridge import project
from review_prices import finite, positive, recent

VERSION = 1
MIN_PEERS = 5
WEIGHTS = {"growth": 20, "value": 20, "industry": 15, "edge": 15, "balance": 10, "capital": 10}
HURDLE = 15
LIMIT = 20
SECTOR_SLOTS = 2
PRICE_DAYS = 6


def clip(n, lo, hi):
    return max(lo, min(hi, n))


def rounded(x):
    return round(x, 2) if finite(x) else None


def cut(x, lo, hi):
    """Linear rather than an on/off bonus for landing just above a boundary."""
    return clip((x - lo) / (hi - lo), 0, 1) if finite(x) else None


def step(x, n):
    return float(x >= n) if finite(x) else None


def prepare(row, quote, on):
    """Separate data failures from declining fundamentals. Never fill a future release."""
    f = dict(row)
    f["industry"] = industry(f["sic"])
    if not row.get("discrepancy") and not row.get("partial"):
        f.update(priced(row, quote))
    f.update(
        {
            k: quote[k]
            for k in ("price", "market", "forward", "forwardSource", "dollars", "vendor")
            if k in quote
        }
    )
    if row.get("partial") and (quote.get("conflict") or not (f.get("matched") or positive(f.get("market")))):
        for key in ("price", "market", "forward", "forwardSource", "dollars", "vendor"):
            f.pop(key, None)

    def missing():
        if not recent(f.get("filed"), on, 150) or not recent(f.get("end"), on, 150) or f["filed"] < f["end"]:
            return "filing"
        if f["sic"] in ("6770", "9995", "9999") or f["industry"] in ("기타", "업종 미확인"):
            return "scope"
        if f.get("discrepancy"):
            return "discrepancy"
        if f.get("partial") in ("noSales", "outlay", "annualQuarter"):
            return f["partial"]
        if not positive(quote.get("price")):
            return "price"
        if quote.get("conflict") or (not f.get("matched") and not positive(f.get("market"))):
            return "identity"
        if not positive(f.get("shares")) or not positive(f.get("cap")) or not finite(f.get("dilution")):
            return "shares"
        if (
            abs(f.get("marketDiff", 0)) > 15
            or f.get("rechecked")
            and ("marketDiff" not in f or abs(f["marketDiff"]) > 10)
        ):
            return "scale"
        if f["price"] < 1 or f["cap"] < 100e6 or (f.get("dollars") or 0) < 250000:
            return "size"
        if f.get("quarters", 0) < 6 or not all(
            finite(f.get(k)) for k in ("growth", "prior", "perShare", "net")
        ):
            return "history"
        if f["family"] == "business":
            if f.get("base", 0) < 10e6 or f.get("sales", 0) < 40e6 or not positive(f.get("quarter")):
                return "base"
        elif not positive(f.get("equity")) or f["equity"] < 25e6 or not positive(f.get("base")):
            return "capital"
        if abs(f["dilution"]) > 40:
            return "scale"

    err = missing()
    if err:
        f["wait"] = err
    return f


def groups(r):
    # Never pool banks, insurers, REITs or other financial firms with each
    # other merely to achieve a desired minimum sample.
    sic = r["sic"]
    depth = 4 if sic in ("6199", "6798", "6324", "6282") else 2
    for n in range(4, depth - 1, -1):
        yield r["family"], sic[:n]
    if r["family"] == "business" and depth == 2 and not sic.startswith("6"):
        yield "context", r["industry"]


def basis_peers(peers, code):
    sales = [x for x in peers if positive(x.get("sales")) and x["family"] == "business"]
    growth = [x["growth"] for x in peers]
    evidence = keep(
        code=code,
        n=len(peers),
        growth=mid(growth),
        breadth=divide(sum(v > 0 for v in growth), len(peers)),
        change=mid([x.get("acceleration") for x in peers], MIN_PEERS),
        margin=mid([x.get("opMargin") for x in sales], MIN_PEERS),
        netMargin=mid([x.get("netMargin") for x in sales], MIN_PEERS),
        roe=mid([x.get("roe") for x in peers], MIN_PEERS),
        gross=mid([x.get("gross") for x in sales], MIN_PEERS),
    )
    keys = ("pe", "forward", "ps", "cashYield") if sales else ("pe", "pb", "forward")
    for k in keys:
        values = [x[k] for x in peers if finite(x.get(k)) and (k == "cashYield" or positive(x[k]))]
        if len(values) >= MIN_PEERS:
            evidence[k] = round(median(values), 5)
            evidence[k + "N"] = len(values)
    return evidence


def path(f, peers):
    """A price-independent growth path. Fade operating momentum over three years."""
    pace = mid([f.get("growth"), f.get("prior"), f.get("annual")], 2)
    if pace is None or not finite(peers.get("growth")):
        return {}
    # Fast growth cannot compound forever. A low profit base or a temporary
    # surge in commodity prices must not extrapolate directly into the price.
    trend = clip(pace, -20, 40 if f["family"] == "business" else 25)
    anchor = clip(peers["growth"], -5, 12)
    series = [trend, (2 * trend + anchor) / 3, (trend + 2 * anchor) / 3]
    compound = 1
    for x in series:
        compound *= 1 + x / 100
    growth = (compound ** (1 / 3) - 1) * 100
    result = dict(
        trend=round(trend, 2),
        anchor=round(anchor, 2),
        rates=[round(x, 2) for x in series],
        operating=round(growth, 2),
    )
    profit = positive(f.get("net")) and positive(f.get("pe"))
    if f["family"] != "business":
        if f["family"] == "reit" or not profit:
            return result
        # For lenders/insurers use the net-income path directly.
        if positive(peers.get("roe")) and positive(f.get("roe")) and f["roe"] > 1.75 * peers["roe"]:
            result["peak"] = True
            growth = 100 * ((compound * (0.5 + 0.5 * peers["roe"] / f["roe"])) ** (1 / 3) - 1)
        return dict(result, growth=round(growth, 2))
    current = f.get("netMargin")
    if not finite(current):
        return result
    if not profit:
        return result
    # Only modest margin normalization toward the sector. A recent
    # operating deterioration cannot turn into assumed margin expansion.
    normal = peers.get("netMargin", current)
    adjustment = clip((normal - current) * 0.25, -4, 1)
    improvement = f.get("improvement", 0)
    adjustment = min(adjustment, clip(improvement * 0.25, -2, 1))
    margin = current + adjustment
    if (
        "netMargin" in peers
        and current > normal
        and (
            (trend >= 30 and peers["growth"] >= 20)
            or (current - f.get("prevMargin", current) >= 8 and current >= normal + 8)
        )
    ):
        result["peak"] = True
        margin = min(margin, 0.5 * (current + max(0, normal)))
    if finite(f.get("ttmMargin")):
        margin = min(margin, f["ttmMargin"])
    if not positive(margin) or current <= 0:
        return result
    growth = 100 * ((compound * margin / current) ** (1 / 3) - 1)
    return dict(result, margin=round(margin, 3), growth=round(clip(growth, -70, 50), 2))


def valuation(f, p, *, business_line=False):
    model = path(f, p)
    # A lender's rebound in net income need not represent repeatable
    # growth in earning assets. At constant ROE and without fresh capital,
    # even full earnings retention supports only ROE in annual book growth.
    # Stress the base case at the lower of that and observed equity growth.
    # Never increase the operating estimate or change the historic SIC model.
    if business_line and f["family"] == "finance" and finite(model.get("growth")):
        if not all(finite(f.get(k)) for k in ("roe", "bookGrowth")):
            return {k: v for k, v in model.items() if k != "growth"}
        limit = round(max(0.0, min(f["roe"], f["bookGrowth"])), 2)
        model.update(capitalCap=limit, beforeCap=model["growth"], growth=min(limit, model["growth"]))
    if not positive(p.get("pe")) or not model or f["family"] == "reit":
        return model
    special = f["family"] == "finance"
    profit = positive(f.get("pe"))
    if special and not profit:
        return model
    target = min(p["pe"], 22 if special else 32)
    dilution = max(0, f["dilution"])
    if profit and not finite(model.get("growth")):
        return model
    start = f.get("pe") if profit else f.get("ps")
    if not positive(start):
        return model
    if profit:
        target = min(target, 1.25 * start)
    scenarios = []
    for i in (-1, 0, 1):
        # The bull case is not used to pick or sort any issuer.
        multiple = target * (1 + i * 0.25)
        growth = (model["growth"] if profit else model["operating"]) + 10 * i
        args = dict(
            mode="profit" if profit else "margin",
            price=f["price"],
            start=start,
            multiple=round(multiple, 4),
            dilution=round(max(0, dilution - 2 * i), 2),
            growth=round(growth, 2),
            hurdle=HURDLE,
        )
        if not profit:
            # Explicit stress case only. No loss-maker can be "cheap" on
            # an assumed return to profitability.
            args["margin"] = (-5, 5, 10)[i + 1]
        z = project(**args)
        if not z:
            return model
        scenarios.append(
            dict(
                **args,
                **{
                    k: rounded(z[k])
                    for k in ("annual", "exit", "present", "total", "need", "needMargin", "gap", "target")
                    if k in z
                },
            )
        )
    return dict(model, cases=scenarios)


def compare(f, p):
    data = {}
    for k in ("pe", "ps", "pb", "cashYield", "forward"):
        gap = diff(f.get(k), p.get(k)) if k == "cashYield" else change(f.get(k), p.get(k))
        if finite(gap):
            data[k] = rounded(gap)
    return data


def scores(f, p, model, gaps):
    """Reweight known inputs only and disclose both availability and the denominator."""
    finance = f["family"] == "finance"
    g = f.get
    rel = diff(f["growth"], p.get("growth"))
    case = model.get("cases", [{}, {}])[1]
    parts = {
        "growth": [
            cut(g("growth"), 0, 30),
            cut(g("prior"), 0, 25),
            cut(g("annual"), 0, 25),
            cut(g("perShare"), 0, 25),
            cut(g("acceleration"), -10, 10),
        ],
        "value": [
            cut(gaps.get("pe"), 25, -30),
            cut(gaps.get("pb" if finance else "ps"), 25, -30),
            cut(case.get("gap"), -15, 15) if positive(g("net")) else None,
        ],
        "industry": [cut(p.get("growth"), -5, 15), cut(p.get("breadth"), 30, 80), cut(p.get("change"), -8, 8)],
    }
    if finance:
        parts.update(
            edge=[cut(rel, -5, 20), cut(diff(g("roe"), p.get("roe")), -5, 8), cut(g("roe"), 3, 16)],
            balance=[cut(g("capitalRatio"), 3, 15), cut(g("capitalShift"), -2, 1), step(g("net"), 1)],
            capital=[cut(g("dilution"), 8, -2), cut(g("bookGrowth"), -5, 15), cut(g("up"), 1, 4)],
        )
    else:
        parts["value"].append(cut(gaps.get("cashYield"), -3, 4))
        parts.update(
            edge=[
                cut(rel, -5, 20),
                cut(diff(g("opMargin"), p.get("margin")), -5, 10),
                cut(g("improvement"), -3, 6),
                cut(diff(g("gross"), p.get("gross")), -5, 15),
            ],
            balance=[
                cut(g("liquidity"), 0.65, 2),
                cut(g("liabilities"), 90, 25),
                cut(g("conversion"), 40, 120),
                step(g("fcf"), 1),
            ],
            capital=[
                cut(g("dilution"), 10, -2),
                cut(g("sbcRate"), 12, 0),
                cut(g("cashMargin"), -2, 15),
                step(g("afterSbc"), 1),
            ],
        )
    marks, coverage = {}, 0
    for key, values in parts.items():
        subset = [v for v in values if finite(v)]
        if subset:
            marks[key] = round(100 * sum(subset) / len(subset), 1)
            coverage += WEIGHTS[key] * len(subset) / len(values)
    unit = sum(WEIGHTS[k] for k in marks)
    return dict(
        score=round(sum(WEIGHTS[k] * v for k, v in marks.items()) / unit, 1) if unit else None,
        coverage=round(100 * coverage / sum(WEIGHTS.values())),
        marks=marks,
    )


def issues(f, model):
    g = f.get
    flags = []
    if model.get("peak"):
        flags.append("peak")
    if f["dilution"] > 10:
        flags.append("dilution")
    if f["perShare"] <= 0 < f["growth"]:
        flags.append("perShare")
    if (g("growth") > 100 and g("prior") < 0) or (g("growth") - g("prior") > 150):
        flags.append("base")
    if f["family"] != "business":
        if not positive(g("capitalRatio")) or f["capitalRatio"] < 4 or g("capitalShift", 0) < -3:
            flags.append("thin")
    else:
        if g("liquidity", 1) < 0.7 or g("liabilities", 0) >= 95:
            flags.append("debt")
        if g("sbcRate", 0) > 12:
            flags.append("sbc")
        if g("runway", 10000) < 12:
            flags.append("funding")
        if g("improvement", 0) < -3 or g("grossDelta", 0) < -5:
            flags.append("margin")
        if g("receivables", 0) > max(15, f["growth"] + 25) or g("inventory", 0) > max(20, f["growth"] + 35):
            flags.append("stock")
        if f["net"] > 0 and (g("op", 1) <= 0 or g("opMargin", 1) <= 0 or g("conversion", 100) < 40):
            flags.append("earnings")
        if g("fcf", 1) < 0:
            flags.append("burn")
        if g("afterSbc", 1) < 0:
            flags.append("owner")
    cases = model.get("cases")
    if cases and cases[0].get("total", 0) < -35:
        flags.append("downside")
    return flags


def categories(f, p, gaps):
    tags = []
    g = f.get
    if g("growth") >= 15 and g("prior") >= 10 and g("perShare") >= 10:
        tags.append("compound")
    if g("growth") >= 10 and g("acceleration", 0) >= 10:
        tags.append("accelerate")
    if g("growth") >= 5 and g("prior") <= 0:
        tags.append("recovery")
    if g("net", 0) > 0 and g("prevNet", 1) <= 0:
        tags.append("profit")
    if f["family"] == "business":
        if g("improvement", 0) >= 3:
            tags.append("margin")
        if g("fcf", 0) > 0 and g("previousCash", 1) <= 0:
            tags.append("cash")
        if g("growth") >= p.get("growth", 0) + 10 and g("opMargin", -100) > p.get("margin", 100) + 5:
            tags.append("edge")
    elif f["family"] == "finance" and g("roe", 0) > p.get("roe", 1e6) and g("bookGrowth", 0) > 0:
        tags.append("roe")
    if min(gaps.get("pe", 0), gaps.get("pb" if f["family"] == "finance" else "ps", 0)) <= -15:
        tags.append("discount")
    return tags


def discount_basis(gaps, finance):
    """A discount and its displayed evidence must follow the same branch."""
    if gaps.get("pe", 1000) <= -10:
        return "pe"
    if gaps.get("pe", 1000) <= 10:
        capital = "pb" if finance else "ps"
        if gaps.get(capital, 1000) <= -15:
            return capital
        if not finance and gaps.get("cashYield", 0) >= 1:
            return "cashYield"


def evaluate(f, p, *, business_line=False):
    if not business_line and not p["code"].isdigit():
        return dict(status="hold", reason="broad", peer=p, flags=[], tags=[])
    if f["family"] == "reit":
        return dict(status="hold", reason="reit", peer=p, flags=[], tags=[])
    model = valuation(f, p, business_line=business_line)
    gaps = compare(f, p)
    marks = scores(f, p, model, gaps)
    flags = issues(f, model)
    tags = categories(f, p, gaps)
    case = model.get("cases", [{}, {}])[1]
    result = dict(peer=p, model=model, gaps=gaps, flags=flags, tags=tags, **marks)
    finance = f["family"] == "finance"
    valid = all(
        finite(f.get(k))
        for k in (
            ("roe", "bookGrowth", "capitalRatio", "capitalShift")
            if finance
            else ("opMargin", "improvement", "ttmMargin", "fcf", "liabilities")
        )
    )
    rising = f["growth"] >= 8 and f["prior"] >= 0 and f["perShare"] >= 5
    recovering = f["growth"] > 0 and any(
        t in tags for t in ("cash", "profit", "recovery", "margin", "accelerate")
    )
    evidence = (
        f.get("roe", 0) >= 7
        if finance
        else positive(f.get("op")) and positive(f.get("opMargin")) and positive(f.get("fcf"))
    )
    affordable = discount_basis(gaps, finance)
    # Missing cash evidence never upgrades a name. A separate track surfaces
    # inflections without a defensible profit valuation. No forced picks.
    if not business_line and f["sic"] in {"6199", "6799", "6792", "6795"}:
        return dict(result, status="hold", reason="mixed")
    if not positive(f.get("net")):
        return dict(result, status="turn" if recovering else "observe", reason="loss")
    if not case or not positive(p.get("pe")):
        return dict(result, status="hold", reason="exit")
    if not valid or marks["coverage"] < 70:
        return dict(result, status="hold", reason="evidence")
    if not rising:
        return dict(result, status="turn" if recovering else "observe", reason="trend")
    hard = {"dilution", "earnings", "thin", "funding", "debt", "sbc", "owner", "margin", "downside", "stock"}
    if not evidence or hard.intersection(flags):
        return dict(result, status="risk", reason="quality")
    if not affordable:
        return dict(result, status="growth", reason="relative")
    if case["gap"] < 0:
        return dict(result, status="growth", reason="hurdle")
    if marks["score"] < 60:
        return dict(result, status="observe", reason="score")
    return dict(result, status="candidate", reason="passed")


def rank(rows):
    """Preserve every candidate; limit only the diversified tracking basket."""
    sorted_rows = sorted(rows, key=lambda f: (-f["score"], -f["coverage"], f["cik"]))
    use = Counter()
    for i, row in enumerate(sorted_rows):
        row["rank"] = i + 1
        sector = row["industry"]
        if use[sector] < SECTOR_SLOTS and use.total() < LIMIT:
            use[sector] += 1
            row["slot"] = use.total()


def run(facts, quotes, day):
    on = date.fromisoformat(day)
    base = {}
    pool = defaultdict(list)
    ids = Counter(x["cik"] for x in facts.values())
    for t, r in facts.items():
        if t != r["t"] or ids[r["cik"]] != 1:
            raise ValueError("ambiguous issuer")
        f = prepare(r, quotes.get(t, {}), on)
        base[t] = f
        if "wait" in f:
            f.update(status="hold", reason=f["wait"])
            continue
        for group in groups(f):
            pool[group].append(f)
    for f in base.values():
        if f.get("wait"):
            continue
        for key in groups(f):
            peers = [r for r in pool[key] if r["cik"] != f["cik"]]
            if len(peers) >= MIN_PEERS:
                f.update(evaluate(f, basis_peers(peers, key[1])))
                break
        else:
            f.update(status="hold", reason="peers")
    rank([x for x in base.values() if x["status"] == "candidate"])
    return base
