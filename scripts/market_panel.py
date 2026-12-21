"""Build as-reported market observations without stitching later restatements.

Local intermediate for the historical study only. Includes all valid U.S.
issuer IDs, even where the ticker is unknown or subsequently disappears.
"""

import argparse
import datetime as dt
import gzip
import json
import re
from collections import defaultdict
from pathlib import Path

from market_basis import basis, diff, keep
from market_replay_data import BALANCE, EXTRA_BALANCE, FLOW

DURATIONS = {"Q1": 1, "Q2": 2, "Q3": 3, "FY": 4}
CASH = {"ocf": 11, "capex": 12, "sbc": 13}
STOCKS = {"current_assets": 6, "current_liabilities": 7, "total_liabilities": 8, "total_assets": 9}


def documents(panel):
    import duckdb

    db = duckdb.connect()
    result = db.execute("SELECT * FROM read_parquet(?) ORDER BY submitted,adsh", [str(panel)])
    cols = [x[0] for x in result.description]
    try:
        for chunk in iter(lambda: result.fetchmany(4000), []):
            for record in chunk:
                yield dict(zip(cols, record))
    finally:
        db.close()


def instance(r):
    m = re.fullmatch(r"([a-z]{1,5})[-_]?(\d{8})(?:[_x-]?10-?[kq])?_htm\.xml", r.get("instance") or "", re.I)
    if m:
        # FSDS standardizes fiscal week-end dates to calendar month-end.
        # CIK, accession, period, exact ticker and dated directory still bind.
        try:
            actual = dt.date.fromisoformat(m[2])
        except ValueError:
            return None
        if abs((r["ending"] - actual).days) <= 7 and actual <= r["submitted"]:
            return m[1].upper()


def revenue(r, n):
    amounts = {r.get(f"v{i}_{n}_0") for i in range(3)} - {None}
    if len(amounts) == 1:
        return amounts.pop()


def from_ytd(r, prior, name):
    n = DURATIONS[r["fp"]]
    if name == "revenue":
        value = revenue(r, n)
        old = revenue(prior, n - 1)
    elif name in FLOW:
        value = r.get(f"{name}{n}")
        old = prior.get(f"{name}{n - 1}")
    else:
        prefix = {"net_income": 4, "op_income": 3, **CASH}[name]
        value = r.get(f"v{prefix}_{n}_0")
        old = prior.get(f"v{prefix}_{n - 1}_0")
    return value if n == 1 else diff(value, old)


def statement(r, prior):
    """Use the original standalone quarter, or annual less the preceding nine months."""
    n = DURATIONS[r["fp"]]
    if not (
        prior
        and 75 <= (r["ending"] - prior["ending"]).days <= 105
        and DURATIONS[prior["fp"]] == (n - 2) % 4 + 1
    ):
        prior = {}
    core = keep(
        **{name: r.get(f"v{i}_0_0") for name, i in STOCKS.items()},
        **{name: r.get(name) for name in (*BALANCE, *EXTRA_BALANCE)},
    )
    for k in (*CASH, *FLOW):
        value = from_ytd(r, prior, k)
        if value is not None and (k not in {"buyback", "capex", "dividends"} or value >= 0):
            core[k] = value
    if n == 4:
        for key in ("net_income", "op_income", "revenue"):
            value = from_ytd(r, prior, key)
            if value is not None:
                core[key] = value
    else:
        core.update(
            keep(
                net_income=r.get("v4_1_0"),
                op_income=r.get("v3_1_0"),
                revenue=revenue(r, 1),
                gross_profit=r.get("v5_1_0"),
            )
        )
    if core.get("revenue", 0) < 0:
        core.pop("revenue")
    if "ocf" in core and "capex" in core:
        core["fcf"] = core["ocf"] - core["capex"]
    # Annual EPS is not Q4 EPS. Back out the weighted Q4 share count
    # only where the annual and nine-month averages are on compatible bases.
    shares = r.get("diluted1") if n < 4 else None
    if n == 4 and (r.get("diluted4") or 0) > 0 and (prior.get("diluted3") or 0) > 0:
        approx = 4 * r["diluted4"] - 3 * prior["diluted3"]
        if 0.65 <= approx / prior["diluted3"] <= 1.45:
            shares = approx
    if shares and shares > 0:
        core["shares_diluted"] = shares
    return dict(core, end=str(r["ending"]))


def observations(records):
    histories = defaultdict(list)
    latest = {}
    last = None
    for r in records:
        if last and r["submitted"] < last:
            raise ValueError("out of order")
        last = r["submitted"]
        if r["fp"] not in DURATIONS or (r["form"] == "10-K") != (r["fp"] == "FY"):
            continue
        cik = r["cik"]
        prev = latest.get(cik)
        if prev and prev["ending"] >= r["ending"]:
            continue
        q = statement(r, prev)
        hist = histories[cik]
        hist.append(q)
        del hist[:-9]
        latest[cik] = r
        sic = (r["sic"] or "").zfill(4)
        if not (sic.isdigit() and 0 < int(sic) < 9000 and len(sic) == 4):
            continue
        values = basis(sic, hist)
        yield keep(
            cik=cik,
            sic=sic,
            filed=str(r["submitted"]),
            acc=r["adsh"],
            t=instance(r),
            name=r["name"],
            fp=r["fp"],
            basic=r.get("v10_1_0"),
            priorBasic=r.get("v10_1_1"),
            matched=True,
            **values,
        )


def save(panel, output):
    count = 0
    with gzip.open(output, "wt", encoding="utf8", compresslevel=2) as f:
        for x in observations(documents(panel)):
            f.write(json.dumps(x, allow_nan=False, separators=(",", ":")) + "\n")
            count += 1
    print(count, "as-reported observations")


def load(panel):
    with gzip.open(panel, "rt", encoding="utf8") as f:
        for line in f:
            yield json.loads(line)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path)
    parser.add_argument("output", type=Path)
    save(**vars(parser.parse_args()))
