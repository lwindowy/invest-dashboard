"""Report the demand hypothesis by company and decision date, independently of returns.

Results use signed operating profit and the next one or three full years of
reported results. Missing accounts need not coincide with missing prices.
"""

import gzip
import hashlib
import json
from collections import defaultdict

import market_checkup
import market_panel
from market_basis import keep
from market_demand import LINKS, THRESHOLD
from market_summary import summarize
from review_prices import finite, positive

SIGNALS = "01aa81b9df1b3240f916c1bfb520fffff1c13bc31ee079a4a53341383e301541"
PHASES = ("expanding", "mixed", "fading", "insufficient")
COLUMNS = ("peers", "driver", "phase", "slower", "operating12", "operating36", "report12", "report36")


def sealed(path):
    raw = gzip.decompress(path.read_bytes())
    if hashlib.sha256(raw).hexdigest() != SIGNALS:
        raise ValueError("unknown observation set for the demand study")
    data = {}
    for line in raw.splitlines():
        g = json.loads(line)
        for x in g["rows"]:
            k = (g["day"], x["cik"], x["acc"])
            if k in data:
                raise ValueError("duplicate issuer in demand group")
            pulse = x.get("pulse", {})
            data[k] = keep(
                peers=pulse.get("peers", {}).get("phase"),
                driver=pulse.get("driver"),
                phase=pulse.get("phase"),
                slower=pulse.get("slower"),
            )
    return data


def milestone(row, later, years):
    if not later or later.get("cik") != row.get("cik") or later.get("family") != row.get("family"):
        return None
    if row["family"] not in ("business", "finance"):
        return None
    field = "net" if row["family"] == "finance" else "sales"
    if not positive(row.get(field)) or not finite(later.get(field)):
        return None
    if field == "sales" and not finite(later.get("op")):
        return None
    # Compare in whole percentages without rounding the CAGR at the cutoff.
    growth = later[field] * 100**years >= row[field] * (100 + THRESHOLD) ** years
    return growth and (field == "net" or later["op"] > 0)


def measure(rows, label):
    stats = summarize(rows)
    outcomes = [r["pulse"][label] for r in rows if r["pulse"].get(label) is not None]
    return dict(
        verified=len(outcomes),
        met=sum(outcomes),
        **{
            k: stats[k]
            for k in (
                "n",
                "known",
                "issuers",
                "months",
                "mean",
                "median",
                "excess",
                "tech",
                "loss",
                "half",
                "twice",
                "five",
                "floor",
                "dateN",
                "dateWins",
                "equalDateExcess",
                "trim",
            )
            if k in stats
        },
    )


def aggregate(rows, months):
    label = "operating" + str(months)
    groups = defaultdict(list)
    per_link = defaultdict(list)
    for x in rows:
        s = x["pulse"]
        if "peers" in s:
            groups["peers", s["peers"]].append(x)
        if "driver" in s:
            groups["buyers", s["phase"]].append(x)
            per_link[s["driver"], s["phase"]].append(x)
            if s.get("slower"):
                groups["slower", s["phase"]].append(x)
            if any(
                (x["r"].get("rank"), x.get("step") == "pass", (x.get("early") or {}).get("stage") == "relative")
            ):
                groups["selected", s["phase"]].append(x)
    return dict(
        sets={
            scope: {phase: measure(groups[scope, phase], label) for phase in PHASES}
            for scope in ("peers", "buyers", "slower", "selected")
        },
        branches={
            code: {
                phase: measure(per_link[code, phase], label) for phase in PHASES if (code, phase) in per_link
            }
            for code in LINKS
        },
    )


def attach(trials, report, records, source, panel):
    outcomes = sealed(source)
    accounted = set()
    index = market_checkup.index(market_panel.load(panel), {cik for _, cik, _ in outcomes})
    result = defaultdict(list)
    for group in trials:
        month = group["months"]
        if month not in (12, 36):
            continue
        for x in group["records"]:
            row = x["r"]
            key = group["day"], row["cik"], row["acc"]
            x["pulse"] = outcomes[key]
            if x["pulse"]:
                follow = market_checkup.pair(row, index, group["end"], years=month // 12)
                verdict = milestone(row, follow, month // 12)
                x["pulse"]["operating" + str(month)] = verdict
                if verdict is not None:
                    field = "net" if row["family"] == "finance" else "sales"
                    x["pulse"]["report" + str(month)] = [
                        follow["acc"],
                        follow["filed"],
                        field,
                        row[field],
                        follow[field],
                        follow.get("op") if field == "sales" else None,
                    ]
            result[month].append(x)
    for month, rows in result.items():
        report["horizons"][month]["demandStudy"] = aggregate(rows, month)
    report["signals"] = records["signals"] = SIGNALS
    report["demandMap"] = {k: {"source": v[3], "target": v[4], "field": v[2]} for k, v in LINKS.items()}
    keys = records["columns"]
    records["pulse"] = COLUMNS
    for record in records["rows"]:
        row = dict(zip(keys, record))
        key = row["day"], row["cik"], row["acc"]
        signal = outcomes[key]
        accounted.add(key)
        record.append([signal.get(k) for k in COLUMNS] if signal else None)
    if len(accounted) != len(outcomes):
        raise ValueError("price and demand populations differ")
    records["columns"] = tuple(keys) + ("pulse",)
