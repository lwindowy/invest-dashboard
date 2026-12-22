"""How demanding was the modeled income hurdle for similar past issuers?

The comparison runs outside the original rank. Select the closest observation
per distinct issuer *before* reading any outcome. All eligible vintages end
on September 30 of the third subsequent year, including unresolved filings.
No index membership, later securities directory or later prices are used.
"""

import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import median

import market_checkup
import market_potential
import numpy as np
from market_basis import keep
from review_prices import finite, positive

FILE = Path(__file__).with_name("market_analogs.json")
VERSION = 2
LIMIT = 60
MIN_KNOWN = 20
MIN_COVERAGE = 0.60
# A clipped unit distance of one corresponds to the stated change in percentage points.
COMMON = (("growth", 25), ("prior", 25), ("annual", 20), ("dilution", 8))
BUSINESS = COMMON + (
    ("ttmMargin", 12),
    ("netMargin", 10),
    ("improvement", 8),
    ("liabilities", 25),
    ("cashMargin", 10),
)
FINANCE = COMMON + (("roe", 8), ("bookGrowth", 15), ("capitalRatio", 10), ("capitalShift", 3))
COLUMNS = ("year", "cik", "sic", "kind", "features", "from", "to", "profit", "sales", "incomePerHundred")


def cutoff(year):
    return f"{year + 3}-09-30"


def vector(row):
    if row.get("family") not in ("business", "finance") or row.get("sic") in ("6199", "6792", "6795", "6799"):
        return None
    if not finite(row.get("net")) or not all(finite(row.get(k)) for k in ("growth", "prior", "dilution")):
        return None
    finance = row["family"] == "finance"
    size = row.get("equity" if finance else "sales")
    if not positive(size):
        return None
    features = FINANCE if finance else BUSINESS
    values = [round(row[k] / unit, 4) if finite(row.get(k)) else None for k, unit in features]
    if sum(x is not None for x in values) < 6:
        return None
    # A tenfold difference in sales or equity contributes one unit to the distance.
    values.append(round(math.log10(size), 4))
    return ("f" if finance else "b") + ("+" if row["net"] > 0 else "-"), values


def archive(panel):
    from market_business import cohorts
    from market_panel import load

    firms = defaultdict(list)
    fields = {k for k, _ in BUSINESS + FINANCE} | {
        "cik",
        "sic",
        "end",
        "filed",
        "acc",
        "fp",
        "family",
        "quarters",
        "net",
        "op",
        "sales",
        "opMargin",
        "equity",
        "base",
        "perShare",
        "liquidity",
    }
    for row in load(panel):
        if row["filed"] > market_checkup.LAST:
            continue
        firms[row["cik"]].append({k: row[k] for k in fields if k in row})
    pool = []
    for year, row, _, history in cohorts(firms):
        if cutoff(year) > market_checkup.LAST or not (features := vector(row)):
            continue
        kind, values = features
        key = (row["cik"], row["fp"], row["family"])
        aligned = [x for x in history if (x["cik"], x["fp"], x["family"]) == key]
        result = market_checkup.pair(row, {key: aligned}, cutoff(year))
        outcome = None
        profit = sales = None
        if result and finite(result.get("net")):
            outcome = result["acc"]
            # Keep a signed terminal multiple. A zero or a loss cannot meet
            # a positive starting-profit threshold. Turnarounds are binary.
            profit = round(result["net"] / row["net"], 6) if row["net"] > 0 else int(result["net"] > 0)
            if row["family"] == "business":
                sales = market_checkup.cagr(result.get("sales"), row.get("sales"))
        per_hundred = market_potential.realized(row, result)
        pool.append(
            [year, row["cik"], row["sic"], kind, values, row["acc"], outcome, profit, sales, per_hundred]
        )
    return dict(
        version=VERSION,
        asof=market_checkup.LAST,
        columns=list(COLUMNS),
        rows=sorted(pool, key=lambda x: (-x[0], x[1])),
    )


def annual(x):
    return round(100 * (x ** (1 / 3) - 1), 2) if positive(x) else None


class Candidates:
    """Partition by accounting family and income sign. Missing data is not zero."""

    def __init__(self, rows):
        self.rows = rows
        self.issuers = np.array([r[1] for r in rows], dtype=int)
        self.sics = np.array([int(r[2]) for r in rows], dtype=int)
        self.features = np.array([r[4] for r in rows], dtype=float)
        self.vintages = len({r[0] for r in rows})

    def neighbours(self, cik, sic, features):
        diff = np.minimum(np.abs(self.features - np.array(features, dtype=float)), 2)
        distance = np.where(np.isnan(diff), 1, diff).sum(axis=1)
        # Industry context, not a hard cutoff. Still disclose the intersection.
        codes = int(sic)
        distance += (self.sics // 100 != codes // 100).astype(float)
        distance += (self.sics // 10 != codes // 10) * 0.5
        distance[self.issuers == cik] = np.inf
        # Use a stable order by most recent vintage and CIK for tied distances.
        seen = set()
        result = []
        for idx in np.argsort(distance, kind="stable"):
            if distance[idx] > len(features):
                break
            ref = self.rows[idx]
            if ref[1] in seen:
                continue
            seen.add(ref[1])
            result.append(ref)
            if len(result) == LIMIT:
                break
        return result


def describe(row, kind, neighbours, examples):
    n = len(neighbours)
    if not n:
        return None
    known = [r for r in neighbours if finite(r[7])]
    k = len(known)
    evidence = dict(
        n=n,
        known=k,
        industry=sum(r[2][:2] == row["sic"][:2] for r in neighbours),
        first=min(r[0] for r in neighbours),
        last=max(r[0] for r in neighbours),
    )
    if cost := market_potential.comparison(row, [r[9] for r in neighbours]):
        # The previously frozen signal uses the entire peer sample. Show
        # what happens in the subset sharing the same two-digit SIC as well.
        sector = [r for r in neighbours if r[2][:2] == row["sic"][:2]]
        matched = [r[9] for r in sector if finite(r[9])]
        cost["sector"] = keep(
            n=len(sector),
            known=len(matched),
            reached=sum(v >= cost["need"] for v in matched) if len(matched) >= 5 else None,
            median=round(median(matched), 5) if len(matched) >= 5 else None,
        )
        evidence["scale"] = cost
    if k < MIN_KNOWN or k < n * MIN_COVERAGE:
        return dict(evidence, grade="short")
    start = kind.endswith("+")
    values = [r[7] for r in known]
    sales = [r[8] for r in known if finite(r[8])]
    model = row.get("model", {})
    case = (model.get("cases") or [{}, {}])[1]
    income = median(values) if start else None
    out = keep(
        **evidence,
        grade="history",
        positive=sum(v > 0 for v in values),
        median=annual(income),
        terminal=income,
        sales=round(median(sales), 2) if len(sales) >= MIN_KNOWN else None,
    )
    if start and case.get("mode") == "profit" and finite(case.get("need")) and finite(case.get("growth")):
        need = (1 + case["need"] / 100) ** 3
        hits = sum(v >= need for v in values)
        grade = "support" if 2 * hits >= k else "stretch" if 4 * hits < k else "mixed"
        out.update(reached=hits, grade=grade, assumed=sum(v >= (1 + case["growth"] / 100) ** 3 for v in values))
        if positive(income):
            out["guard"] = min(case["growth"], annual(income))
    if examples:
        # Representatives of both tails of operating results, not investment picks.
        if start:
            ordered = sorted(known, key=lambda r: r[7])
            records = [ordered[0], ordered[(len(ordered) - 1) // 2], ordered[-1]]
        else:
            records = [part[0] for v in (0, 1) if (part := [r for r in known if r[7] == v])]
        out["examples"] = [
            keep(
                cik=r[1],
                year=r[0],
                initial=r[5],
                final=r[6],
                positive=r[7] > 0,
                income=annual(r[7]) if start else None,
                sales=r[8],
                scale=r[9],
            )
            for r in records
        ]
    return out


class Reference:
    def __init__(self, library, day):
        if library.get("version") != VERSION or library["columns"] != list(COLUMNS):
            raise ValueError("incompatible reference file")
        date.fromisoformat(day)
        deadline = min(day, library["asof"])
        pools = defaultdict(list)
        for r in library["rows"]:
            if cutoff(r[0]) <= deadline:
                pools[r[3]].append(r)
        self.by_type = {kind: Candidates(rows) for kind, rows in pools.items()}

    def inspect(self, row, *, examples=False):
        if row.get("wait") or row.get("reason") == "notice" or not (features := vector(row)):
            return None
        kind, point = features
        part = self.by_type.get(kind)
        if not part:
            return None
        neighbours = part.neighbours(row["cik"], row["sic"], point)
        return describe(row, kind, neighbours, examples)


def load(path=FILE):
    return json.loads(path.read_bytes())


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path)
    parser.add_argument("--output", type=Path, default=FILE)
    args = parser.parse_args()
    data = archive(args.panel)
    print(len(data["rows"]), "historical records")
    args.output.write_text(json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n")
