"""Supplement the two historical studies with first-issuer and matched controls.

No observation without a known first outcome is replaced by a subsequent one.
Portfolio membership, entry dates and accounting judgements are unchanged.
"""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from market_basis import keep
from market_pairs import MAX_RATIO, NEIGHBORS
from market_recovery import GROUPS
from market_scope import ALTERNATIVE, FIELDS, PPE
from market_summary import write
from review_prices import finite, positive

CONTROL_HASH = "a5331eeb286656a397b4f336265b5187e08c6d157d1fea265cc0142c13cbe87c"
SPEND_HASH = "8aedaf4f7df25296a0b83c41bf90b285bd2ab4b0b36a5398ba1ddf78ef082e0c"
RECOVERY_HASH = "d898cfaff9f96c476c6f477ac799194371e8bf8c232bef46c6241d4438f9d08b"
RECOVERY_FIELDS = (
    "level",
    "sales",
    "margin",
    "funds",
    "price",
    "perShare",
    "opMargin",
    "improvement",
    "fcf",
    "runway",
    "liabilities",
    "peer",
)
MASKS = {"basket": 1, "candidate": 2, "discountTurn": 4, "room": 8, "union": 15}


def bits(r):
    return (
        int(bool(r["slot"])) + 2 * bool(r["rank"]) + 4 * (r["stage"] == "relative") + 8 * (r["step"] == "pass")
    )


def keyed(groups, records):
    index = defaultdict(dict)
    for values in records["rows"]:
        r = dict(zip(records["columns"], values, strict=True))
        d = index[r["day"]]
        if r["cik"] in d:
            raise ValueError("duplicate issuer")
        d[r["cik"]] = r
    if set(index) != {g["day"] for g in groups}:
        raise ValueError("different dates")
    for group in groups:
        data = index[group["day"]]
        actual = {r["cik"]: bits(r) for r in data.values() if bits(r)}
        if (
            len(data) != group["total"]
            or actual != {c: b for c, b, _, _ in group["rows"]}
            or len(actual) != len(group["rows"])
        ):
            raise ValueError("mismatched selections")
        for cik, _, cap, neighbors in group["rows"]:
            if (
                not positive(cap)
                or len(neighbors) not in (0, NEIGHBORS)
                or len(set(x[0] for x in neighbors)) != len(neighbors)
            ):
                raise ValueError("bad size or control count")
            for other, size in neighbors:
                if (
                    other in actual
                    or not positive(size)
                    or max(size, cap) > MAX_RATIO * min(size, cap) + MAX_RATIO
                    or data[cik]["sic"][:2] != data[other]["sic"][:2]
                ):
                    raise ValueError("control mismatch")
            data[cik]["controls"] = [data[other] for other, _ in neighbors]
    return index


def first(items):
    result = {}
    for row in sorted(items, key=lambda x: x["day"]):
        result.setdefault(row["cik"], row)
    return list(result.values())


def gain(row, n):
    data = row["m" + str(n)]
    if isinstance(data, list) and finite(data[0]):
        return data[0]


def average(values, fn=mean):
    return round(fn(values), 3) if values else None


def first_stats(group, n, spy):
    known = [row for row in group if gain(row, n) is not None]
    changes = [gain(row, n) for row in known]
    spread = [gain(row, n) - spy[row["day"]] for row in known]
    return keep(
        total=len(group),
        known=len(known),
        mean=average(changes),
        median=average(changes, median),
        five=sum(x >= 400 for x in changes),
        half=sum(x <= -50 for x in changes),
        loss=sum(x < 0 for x in changes),
        excess=average(spread),
        medianExcess=average(spread, median),
        wins=sum(v > 0 for v in spread),
        lessThree=average(sorted(spread)[:-3]),
        lower=average(
            [(gain(row, n) if gain(row, n) is not None else -100) - spy[row["day"]] for row in group]
        ),
    )


def compare(group, n):
    placed = [row for row in group if row["controls"]]
    used = set()
    outcomes = []
    harsh = []
    for row in placed:
        r = gain(row, n)
        g = [gain(x, n) for x in row["controls"]]
        harsh.append((r if r is not None else -100) - mean(x if x is not None else -100 for x in g))
        if r is None or any(x is None for x in g):
            continue
        used.update(x["cik"] for x in row["controls"])
        outcomes.append(r - mean(g))
    return keep(
        placed=len(placed),
        complete=len(outcomes),
        distinct=len(used),
        gap=average(outcomes),
        median=average(outcomes, median),
        wins=sum(x > 0 for x in outcomes),
        bothMissingLost=average(harsh),
    )


def evaluate(index, report, n):
    spy = {g["day"]: g["benchmarks"]["SPY"]["gain"] for g in report["series"]}
    active = [row for d, members in index.items() if d in spy for row in members.values()]
    if len(active) != report["groups"]["all"]["n"] or any(row["m" + str(n)] is None for row in active):
        raise ValueError("unknown holding period")
    base = first(active)
    lanes = {}
    for name, mask in MASKS.items():
        initial = [r for r in base if bits(r) & mask]
        selected = first(r for r in active if bits(r) & mask)
        lanes[name] = dict(
            eligible=first_stats(initial, n, spy),
            signal=first_stats(selected, n, spy),
            matched=compare(selected, n),
        )
    return dict(baseline=first_stats(base, n, spy), lanes=lanes)


def attach_spending(index, values):
    if set(index) != set(values):
        raise ValueError("unmatched day in spending sensitivity")
    for day, group in values.items():
        for row in group:
            item = dict(zip(FIELDS, row, strict=True))
            r = index[day][item["cik"]]
            if (
                "spending" in r
                or r["acc"] != item["acc"]
                or bits(r)
                or item["before"] != 0
                or item["basis"] not in (PPE, *ALTERNATIVE)
                or not finite(item["ocf"])
                or not finite(item["capex"])
                or item["capex"] < 0
                or item["after"] not in range(0, 15, 2)
                or bool(item["after"] & 2) != (item["reason"] == "passed")
            ):
                raise ValueError("mismatched cash or selection")
            r["spending"] = item


def sensitivity(index, report, n):
    spy = {g["day"]: g["benchmarks"]["SPY"]["gain"] for g in report["series"]}
    active = [r for day, items in index.items() if day in spy for r in items.values()]
    base = first(active)

    def adjusted(r):
        return r.get("spending", {}).get("after")

    def calculate(test):
        cohort = [r for r in active if test(r)]
        new = [r for r in cohort if adjusted(r)]
        return dict(n=len(cohort), added=len(new), first=first_stats(first(new), n, spy))

    selected = first(r for r in active if bits(r) or adjusted(r))
    return dict(
        same=calculate(lambda r: r.get("spending", {}).get("basis") == PPE),
        other=calculate(lambda r: "spending" in r and r["spending"]["basis"] != PPE),
        changed=calculate(lambda r: "spending" in r),
        combined=first_stats(selected, n, spy),
        earliest=first_stats([r for r in base if adjusted(r)], n, spy),
    )


def attach_profiles(index, values):
    if set(index) != set(values):
        raise ValueError("missing observation dates")
    summary = {}
    for day, group in values.items():
        summary[day] = []
        for cik, acc, profile in group:
            r = index[day][cik]
            if (
                "recovery" in r
                or r["acc"] != acc
                or r["reason"] != "loss"
                or profile["level"] not in range(len(GROUPS))
                or set(profile) - set(RECOVERY_FIELDS)
            ):
                raise ValueError("different pre-profit cohort")
            r["recovery"] = profile
            summary[day].append([cik, *(profile.get(k) for k in RECOVERY_FIELDS)])
    return summary


def recovery_study(index, report, n):
    spy = {g["day"]: g["benchmarks"]["SPY"]["gain"] for g in report["series"]}
    all_rows = [r for day, items in index.items() if day in spy for r in items.values()]
    initial = first(all_rows)
    study = {}
    for number, label in enumerate(GROUPS):

        def stage(group):
            return [r for r in group if r.get("recovery", {}).get("level", -1) >= number]

        repeated = stage(all_rows)
        selected = first(repeated)
        stats = dict(
            n=len(repeated), signal=first_stats(selected, n, spy), initial=first_stats(stage(initial), n, spy)
        )
        if int(n) >= 36:
            # Only the 36-month admission window is used for accounts, even
            # when a separate 60-month price follow-up exists.
            linked = [r for r in selected if r.get("observed")]
            if any(r["observed"]["status"] not in ("turn", "negative") for r in linked):
                raise ValueError("inconsistent initial income")

            def result(rows):
                values = [gain(r, n) for r in rows if gain(r, n) is not None]
                return dict(
                    total=len(rows),
                    known=len(values),
                    five=sum(x >= 400 for x in values),
                    half=sum(x <= -50 for x in values),
                    median=average(values, median),
                )

            stats["accounting"] = {
                k: result([r for r in selected if (r.get("observed") or {}).get("status") == k])
                for k in ("turn", "negative", None)
            }
            stats["accounting"]["unknown"] = stats["accounting"].pop(None)
        study[label] = stats
    return study


def build(controls, folder, spending, recovery):
    raw = controls.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CONTROL_HASH:
        raise ValueError("the match list was not frozen on the same basis")
    frozen = json.loads(raw)
    extra = spending.read_bytes()
    if hashlib.sha256(extra).hexdigest() != SPEND_HASH:
        raise ValueError("unexpected supplemental capex sensitivity")
    data = json.loads(extra)
    profiles = recovery.read_bytes()
    if hashlib.sha256(profiles).hexdigest() != RECOVERY_HASH:
        raise ValueError("different pre-profit assumptions")
    losses = json.loads(profiles)
    if tuple(data["columns"]) != FIELDS:
        raise ValueError("column order mismatch")
    for era, aggregate, audit in (
        ("main", "market-validation", "market-records"),
        ("vintage", "market-vintages", "market-vintage-records"),
    ):
        outputs = folder / (aggregate + ".json"), folder / (audit + ".json")
        report, records = [json.loads(path.read_bytes()) for path in outputs]
        if report["asof"] != records["asof"] or report.get("vintage") != records.get("vintage"):
            raise ValueError("study dates do not match")
        index = keyed(frozen[era], records)
        attach_spending(index, data[era])
        # Preserve the original incremental export order on a clean rebuild too.
        for obj in (report, records):
            for field in (
                "controls",
                "matches",
                "spendVersion",
                "spendData",
                "recoveryVersion",
                "recoveryFields",
                "recoveryData",
            ):
                obj.pop(field, None)
        report["controls"] = records["controls"] = CONTROL_HASH
        records["matches"] = {x["day"]: x["rows"] for x in frozen[era]}
        records["spendVersion"] = report["spendVersion"] = SPEND_HASH
        records["spendData"] = data[era]
        records["recoveryVersion"] = report["recoveryVersion"] = RECOVERY_HASH
        records["recoveryFields"] = RECOVERY_FIELDS
        records["recoveryData"] = attach_profiles(index, losses[era])
        for n, h in report["horizons"].items():
            h["issuerStudy"] = evaluate(index, h, n)
            h["spending"] = sensitivity(index, h, n)
            h["recovery"] = recovery_study(index, h, n)
            s = h["issuerStudy"]["lanes"]["union"]
            print(era, n, s["signal"]["total"], s["matched"]["complete"], s["matched"].get("gap"))
        write(outputs[0], report)
        write(outputs[1], records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("controls", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--spending", type=Path, required=True)
    parser.add_argument("--recovery", type=Path, required=True)
    build(**vars(parser.parse_args()))
