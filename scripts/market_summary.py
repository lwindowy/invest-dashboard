"""Summaries of rolling outcomes. Repeated cohorts are not independent trades."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

import market_analogs
import market_checkup
import market_potential
from market_basis import keep
from market_outcomes import HORIZONS
from market_panel import load
from market_prices import END
from market_screen import VERSION
from market_turns import classify

GROUPS = (
    "basket",
    "candidate",
    "simple",
    "discount",
    "turn",
    "early",
    "discountTurn",
    "sustained",
    "room",
    "union",
    "all",
)
COST = 0.0025


def within(x, key):
    r = x["r"]
    if key == "basket":
        return "slot" in r
    if key == "candidate":
        return "rank" in r
    if key == "simple":
        return r["growth"] >= 15 and r["prior"] >= 10
    if key == "discount":
        return r.get("gaps", {}).get("pe", 0) <= -15
    if key == "turn":
        return r["status"] == "turn"
    if key == "early":
        return bool(x.get("early"))
    if key == "discountTurn":
        return (x.get("early") or {}).get("stage") == "relative"
    if key == "sustained":
        return bool(x.get("step"))
    if key == "room":
        return x.get("step") == "pass"
    if key == "union":
        return any(within(x, group) for group in ("candidate", "discountTurn", "room"))
    if key == "all":
        return True
    raise ValueError(key)


def avg(values, fn=mean):
    items = list(values)
    return round(fn(items), 3) if items else None


def summarize(rows):
    usable = [x for x in rows if "gain" in x["z"]]
    n, k = len(rows), len(usable)
    gains = [x["z"]["gain"] for x in usable]

    def edge(t):
        return [x["z"]["gain"] - x[t] for x in usable]

    wins = sum(v > 0 for v in edge("SPY"))
    net = [100 * ((1 + g / 100) * (1 - COST) / (1 + COST) - 1) for g in gains]
    declines = [x["z"]["drawdown"] for x in usable if x["z"].get("drawdown") is not None]
    top = max(usable, key=lambda x: x["z"]["gain"])["r"]["cik"] if usable else None
    date_buckets = defaultdict(list)
    first = {}
    for x in usable:
        date_buckets[x["day"]].append(x["z"]["gain"] - x["SPY"])
    for x in sorted(rows, key=lambda row: row["day"]):
        first.setdefault(x["r"]["cik"], x["z"].get("gain"))
    return keep(
        n=n,
        known=k,
        issuers=len({x["r"]["cik"] for x in rows}),
        months=len({x["day"] for x in rows}),
        mean=avg(gains),
        net=avg(net),
        median=avg(gains, median),
        matched=avg(x["z"]["gain"] - x["control"] for x in usable if "control" in x),
        matchedN=sum("control" in x for x in usable),
        excess=avg(edge("SPY")),
        tech=avg(edge("QQQ")),
        wins=wins,
        medianExcess=avg(edge("SPY"), median),
        trim=avg(x["z"]["gain"] for x in usable if x["r"]["cik"] != top),
        first=avg(a for a in first.values() if a is not None),
        firstN=sum(a is not None for a in first.values()),
        equalDateExcess=avg(mean(z) for z in date_buckets.values()),
        dateN=len(date_buckets),
        dateWins=sum(mean(z) > 0 for z in date_buckets.values()),
        splits=sum(bool(x["z"].get("splits") or x["z"].get("adjusted")) for x in usable),
        loss=sum(g < 0 for g in gains),
        half=sum(g <= -50 for g in gains),
        zero=sum(g <= -100 for g in gains),
        twice=sum(g >= 100 for g in gains),
        five=sum(g >= 400 for g in gains),
        ten=sum(g >= 900 for g in gains),
        drawdown=avg(declines, median),
        paths=len(declines),
        worst=min(declines, default=None),
        floor=round((sum(gains) - (n - k) * 100) / n, 2) if n else None,
        floorExcess=avg(x["z"].get("gain", -100) - x["SPY"] for x in rows),
        closeOnly=avg(x["z"]["gain"] for x in usable if x["z"]["status"] == "close"),
        exits=sum(x["z"]["status"] in {"cash", "cancel", "reported"} for x in rows),
        lower=round(100 * wins / n, 2) if n else None,
        upper=round(100 * (wins + n - k) / n, 2) if n else None,
    )


def side_by_side(rows):
    return {key: summarize([x for x in rows if within(x, key)]) for key in GROUPS}


def annotate(trial):
    """Within each decision/industry, compare with known non-candidates, excluding self."""
    agg = defaultdict(list)
    for x in trial["records"]:
        if "gain" in x["z"] and "rank" not in x["r"]:
            agg[x["r"]["industry"]].append(x["z"]["gain"])
    for x in trial["records"]:
        x["early"] = classify(x["r"])
        x.update(
            day=trial["day"], SPY=trial["benchmarks"]["SPY"]["gain"], QQQ=trial["benchmarks"]["QQQ"]["gain"]
        )
        if "rank" in x["r"] and len(group := agg[x["r"]["industry"]]) >= 5:
            x["control"] = mean(group)


def brief(rows):
    return {
        k: slim([x for x in rows if within(x, k)])
        for k in ("all", "candidate", "basket", "early", "discountTurn", "room", "sustained", "union")
    }


def slim(rows):
    return {
        k: v
        for k, v in summarize(rows).items()
        if k
        in (
            "n",
            "issuers",
            "known",
            "mean",
            "median",
            "wins",
            "loss",
            "twice",
            "half",
            "excess",
            "drawdown",
            "matched",
        )
    }


def detail(x):
    r, z = x["r"], x["z"]
    base = (r.get("model", {}).get("cases") or [None, {}])[1]
    return keep(
        day=x["day"],
        t=r["t"],
        cik=r["cik"],
        name=r["name"],
        filed=r["filed"],
        acc=r["acc"],
        industry=r["industry"],
        sic=r["sic"],
        family=r["family"],
        status=r["status"],
        reason=r["reason"],
        score=r.get("score"),
        rank=r.get("rank"),
        slot=r.get("slot"),
        entry=x["entry"],
        growth=r["growth"],
        prior=r["prior"],
        dilution=r["dilution"],
        pe=r.get("pe"),
        peer=r.get("peer", {}).get("pe"),
        margin=r.get("opMargin"),
        estimate=base.get("growth") if base.get("mode") == "profit" else None,
        need=base.get("need"),
        early=x.get("early"),
        step=x.get("step"),
        observed=x.get("observed"),
        reference=x.get("reference"),
        flags=r.get("flags"),
        z=z,
        SPY=x["SPY"],
        QQQ=x["QQQ"],
    )


def examples(rows):
    """Expose failures and false negatives by the same rules as the winners."""
    result = []
    known = [x for x in rows if "gain" in x["z"]]
    used = set()

    def choose(label, items, descending, limit=4):
        count = 0
        for x in sorted(items, key=lambda r: r["z"]["gain"], reverse=descending):
            key = x["r"]["cik"]
            if key in used:
                continue
            result.append(dict(detail(x), kind=label))
            used.add(key)
            count += 1
            if count == limit:
                break

    picked = [x for x in known if within(x, "candidate")]
    choose("loss", [x for x in picked if x["z"]["gain"] < 0], False)
    choose("hit", [x for x in picked if x["z"]["gain"] > x["SPY"] and x["z"]["gain"] > 0], True)
    choose("miss", [x for x in known if "rank" not in x["r"] and x["z"]["gain"] >= 100], True)
    choose("risk", [x for x in known if "rank" not in x["r"] and x["z"]["gain"] <= -50], False)
    choose("exit", [x for x in known if x["z"].get("event")], False)
    # Both tails of the exploratory rule, independent of the original rank.
    used.clear()
    alternate = [x for x in known if within(x, "discountTurn")]
    choose("turnLoss", [x for x in alternate if x["z"]["gain"] < 0], False)
    choose("turnHit", [x for x in alternate if x["z"]["gain"] > max(0, x["SPY"])], True)
    used.clear()
    growth = [x for x in known if within(x, "room")]
    choose("roomLoss", [x for x in growth if x["z"]["gain"] < 0], False)
    choose("roomHit", [x for x in growth if x["z"]["gain"] > max(0, x["SPY"])], True)
    return result


def buckets(rows, key):
    result = defaultdict(list)
    for x in rows:
        result[key(x)].append(x)
    return result


def guard(rows):
    errors = []
    for item in rows:
        actual = item.get("observed", {})
        ref = item.get("reference", {})
        if "assumed" not in actual or "terminal" not in ref:
            continue
        base = (1 + actual["assumed"] / 100) ** 3
        observed = actual["factor"]
        adjusted = min(base, ref["terminal"])
        errors.append((abs(base - observed), abs(adjusted - observed), abs(1 - observed)))
    grades = defaultdict(list)
    for x in rows:
        grades[x.get("reference", {}).get("grade", "short")].append(x)
    return keep(
        count=len(errors),
        base=avg((a for a, b, c in errors), median),
        guard=avg((b for a, b, c in errors), median),
        flat=avg((c for a, b, c in errors), median),
        better=sum(b < a for a, b, c in errors),
        worse=sum(b > a for a, b, c in errors),
        levels={
            name: dict(prices=slim(subset), filings=market_checkup.evaluate(subset))
            for name, subset in grades.items()
        },
    )


def tested(subset):
    # Includes prices lacking a later filing, and filings lacking a later
    # price. Only the joint table requires both observations.
    paired = []
    for x in subset:
        actual = x.get("observed", {}).get("scale")
        need = x.get("reference", {}).get("scale", {}).get("need")
        if actual is not None and need is not None:
            paired.append((actual >= need, x["z"].get("gain")))
    both = [(hit, gain >= 100 * (1.15**3 - 1)) for hit, gain in paired if gain is not None]
    return dict(
        prices=summarize(subset),
        linked=len(paired),
        hit=sum(hit for hit, _ in paired),
        joint=len(both),
        both=sum(hit and won for hit, won in both),
        onlyPrice=sum(not hit and won for hit, won in both),
        onlyIncome=sum(hit and not won for hit, won in both),
        neither=sum(not hit and not won for hit, won in both),
    )


def price_check(rows):
    sustained = [x for x in rows if within(x, "sustained")]
    eligible = [x for x in sustained if x["step"] == "pass"]
    new = [x for x in eligible if not within(x, "candidate") and not within(x, "discountTurn")]
    return dict(
        stages=dict(Counter(x["step"] for x in sustained)),
        passed=tested(eligible),
        losses=tested([x for x in eligible if x["r"]["net"] <= 0]),
        other=tested([x for x in sustained if x["step"] == "price"]),
        increment=tested(new),
        union=tested(
            [x for x in rows if within(x, "candidate") or within(x, "discountTurn") or within(x, "room")]
        ),
    )


def horizon(trials):
    rows = [x for g in trials for x in g["records"]]
    examples_list = examples(rows)
    hits = Counter(x["r"]["reason"] for x in rows if x["z"].get("gain", 0) >= 400)
    return dict(
        groups=side_by_side(rows),
        priceCheck=price_check(rows),
        guard={
            k: guard([x for x in rows if within(x, k)])
            for k in ("basket", "candidate", "all", "early", "discountTurn")
        },
        checkup={k: market_checkup.evaluate([x for x in rows if within(x, k)]) for k in GROUPS}
        if trials[0]["months"] == 36
        else {},
        series=[
            dict(
                day=g["day"],
                start=g["start"],
                end=g["end"],
                benchmarks=g["benchmarks"],
                sets=brief(g["records"]),
            )
            for g in trials
        ],
        eras={
            name: side_by_side(subset)
            for name, subset in buckets(rows, lambda x: "early" if x["day"] < "2024" else "later").items()
        },
        sectors={k: brief(subset) for k, subset in sorted(buckets(rows, lambda x: x["r"]["industry"]).items())},
        outcomes=dict(Counter(x["z"]["status"] for x in rows)),
        examples=examples_list,
        fiveReasons=dict(hits),
        stages={
            key: slim(values)
            for key, values in buckets(
                [x for x in rows if x.get("early")], lambda x: x["early"]["code"]
            ).items()
        },
    )


def summary(trials):
    library = market_analogs.load()
    memos = {}
    for g in trials:
        annotate(g)
        if g["day"] not in memos:
            reference = market_analogs.Reference(library, g["day"])
            memos[g["day"]] = {x["r"]["cik"]: reference.inspect(x["r"]) for x in g["records"]}
        for x in g["records"]:
            if note := memos[g["day"]][x["r"]["cik"]]:
                x["reference"] = note
            x["step"] = market_potential.stage(x["r"], x.get("reference", {}).get("scale"))
    return dict(
        version=VERSION,
        asof=END,
        fee=COST * 100,
        horizons={
            m: horizon([g for g in trials if g["months"] == m])
            for m in HORIZONS
            if any(g["months"] == m for g in trials)
        },
    )


# One compact row per issuer and decision. Only already-public filing IDs
# and derived research results, no raw prices or private watch holdings.
HEADINGS = (
    "day",
    "t",
    "cik",
    "acc",
    "sic",
    "status",
    "reason",
    "slot",
    "rank",
    "score",
    "growth",
    "prior",
    "pe",
    "ps",
    "dilution",
    "industry",
    "entry",
    "filed",
    "change",
    "stage",
    "backing",
    "step",
    "scale",
    "observed",
    "m6",
    "m12",
    "m36",
)


def audit(trials, *, headings=HEADINGS):
    cache = {}
    for trial in trials:
        for entry in trial["records"]:
            r, z = entry["r"], entry["z"]
            turn = entry.get("early") or {}

            def small(n):
                return round(n, 2) if type(n) in (int, float) else n

            item = cache.setdefault(
                (trial["day"], r["t"]),
                dict(
                    day=trial["day"],
                    # Export the exact inputs to the simple-growth control.
                    # Rounding 14.9992 or 9.9964 can change membership on replay.
                    **{k: r.get(k) if k in ("growth", "prior") else small(r.get(k)) for k in HEADINGS[1:15]},
                    industry=r.get("industry"),
                    entry=entry.get("entry"),
                    filed=r.get("filed"),
                    change=turn.get("code"),
                    stage=turn.get("stage"),
                    backing=entry.get("reference", {}).get("grade"),
                    step=entry.get("step"),
                    scale=keep(
                        **{
                            k: v
                            for k, v in entry.get("reference", {}).get("scale", {}).items()
                            if k in ("unit", "need", "known", "reached", "n", "median", "multiple", "dilution")
                        }
                    )
                    if entry.get("step")
                    else None,
                ),
            )
            if "observed" in entry:
                item["observed"] = entry["observed"]
            if "gain" in z:
                item["m" + str(trial["months"])] = [z["gain"], z.get("drawdown")] + (
                    [z["status"]] if z["status"] != "close" else []
                )
            else:
                item["m" + str(trial["months"])] = z["status"]
    return dict(
        version=VERSION,
        asof=END,
        columns=headings,
        rows=[[row.get(k) for k in headings] for row in cache.values()],
    )


def write(path, data):
    path.write_text(
        json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )


def export(trial_file, business, output, extension=None, *, panel, frozen, demand=None):
    trials = list(load(trial_file))
    market_checkup.attach(trials, load(panel))
    report = summary(trials)
    report["coverage"] = [
        dict(
            day=x["day"],
            registry=x["registry"],
            listed=x["directory"],
            paired=len(x["obs"]),
            waits=dict(Counter(z["wait"] for z in x["obs"] if "wait" in z)),
        )
        for x in load(frozen)
    ]
    if {x["day"]: x["paired"] - sum(x["waits"].values()) for x in report["coverage"]} != {
        x["day"]: len(x["records"]) for x in trials if x["months"] == 6
    }:
        raise ValueError("decision and trial differ")
    report["business"] = json.loads(business.read_text())
    if extension:
        report["archive"] = json.loads(extension.read_text())
    records = audit(trials)
    if demand:
        import market_demand_study

        market_demand_study.attach(trials, report, records, demand, panel)
    output.mkdir(exist_ok=True, parents=True)
    write(output / "market-validation.json", report)
    write(output / "market-records.json", records)
    print([(n, s["groups"]["basket"]["n"]) for n, s in report["horizons"].items()])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial_file", type=Path)
    parser.add_argument("business", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--extension", type=Path)
    parser.add_argument("--demand", type=Path)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--frozen", type=Path, required=True)
    export(**vars(parser.parse_args()))
