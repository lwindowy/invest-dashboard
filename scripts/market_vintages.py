"""Freeze four historical screens with actual contemporaneous price sheets.

This stage cannot see a future closing price, survivor list, split, exit
or return. Each dated sheet contains the unadjusted price, traded shares
and independent market capitalization. The close dates are inferred from
the modal exact match across daily series, not from the Git commit dates.
"""

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import re
from collections import Counter
from pathlib import Path

import market_analogs
import market_panel
import market_potential
import market_selection
from market_basis import diff, divide, keep
from market_turns import classify
from review_prices import finite, positive

# Availability of the two ticker files uses a full extra business day.
DIRECTORIES = {
    "2020-11-13": (
        "list-2020b.txt",
        "e60922aebbfcd2564b77093cbe2cf44c49db159657277cfde8cf4f0994c3e384",
        "tdp-datsci/financial/00f9baa500293d1365948ce3330a685da8c937be/ticker.txt",
    ),
    "2021-07-27": (
        "list-2021a.txt",
        "d79bdbed8ed400e6701d137bb5dc6f37cb2a3bcb3b69baca0638df453eb2a0a4",
        "Jacob-Lisner/edgar_data/87dd781274b608002614ad9797c841796e15bc9e/ticker_to_CIK.txt",
    ),
}
SHEETS = {
    "2020-12-17": (
        "screen-0.csv",
        "a00d56a507fc0fee7cb785e5b6d79a5a8d8f6e7dc10f541041485bb918d09a8a",
        "jeremylliu/Stock-Algorirthm/70a50ebcfc3a8313407443b6a6f7f2d52b6cf3b5/nasdaq_screener_1608254942356.csv",
    ),
    "2021-03-05": (
        "screen-1.csv",
        "0ec91dbfc1121153223bceb123842a628a9e5aadc6a042e3b86548f277589e67",
        "paulbaron/Le_Bot_Francais/006522e2ee06c4109d28d005fecda78ff2f418b0/RawData/nasdaq_screener.csv",
    ),
    "2021-05-14": (
        "screen-2.csv",
        "fc4978a88901397748d455b0bc27600ccc33f52a910fd57b32976e48c7aae34b",
        "snowshine/mads-591-milestone1/4a27305dff24570ed6f75ec76e00617401126ca0/nasdaq_screener_all.csv",
    ),
    "2021-08-30": (
        "screen-4.csv",
        "85c847dc9a735dee682c953a96fdc803fed17b75b6ac62d0a584a51268b3fc92",
        "moevm/nosql1h21-stock/75c6e44b048cd782b9d2d06215c94d65cf74d0e9/scratching_yahoo_finance/screener_files/nasdaq_screener_1630383874831.csv",
    ),
}


def content(folder, source):
    path, digest, _ = source
    raw = (folder / path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("wrong vintage or bytes for " + path)
    return raw.decode("utf-8-sig")


def registry(data):
    pairs = []
    for line in data.splitlines():
        t, code = line.split("\t")
        if not code.isdigit() or not 0 < int(code) < 10**10:
            raise ValueError("invalid issuer in vintage file")
        pairs.append((int(code), t.upper()))
    ids = Counter(x for x, _ in pairs)
    names = Counter(t for _, t in pairs)
    return {i: t for i, t in pairs if ids[i] == names[t] == 1 and re.fullmatch("[A-Z]{1,5}", t)}


def dollars(text):
    if re.fullmatch(r"\$?\d+(\.\d+)?", text.strip()):
        x = float(text.strip().lstrip("$"))
        if positive(x):
            return x


def sheet(data):
    result = {}
    seen = set()
    for row in csv.reader(io.StringIO(data, newline="")):
        if not row or row[0] == "Symbol":
            continue
        if len(row) != 11:
            raise ValueError("incompatible historical screener")
        t = row[0].strip()
        if not re.fullmatch("[A-Z]{1,5}", t):
            continue
        if t in seen:
            result.pop(t, None)
            continue
        seen.add(t)
        p, volume, cap = (dollars(row[i]) for i in (2, 8, 5))
        if p and volume and cap and finite(p * volume):
            result[t] = dict(price=p, dollars=round(p * volume, 2), market=cap)
    return result


class DatedScreens:
    def __init__(self, folder):
        self.days = list(SHEETS)
        self.sheets = {d: sheet(content(folder, src)) for d, src in SHEETS.items()}
        if any(len(q) < 3500 for q in self.sheets.values()):
            raise ValueError("partial quote sheet")

    def at(self, i):
        return self.sheets[self.days[i]]


def trailing_cash(form, prior, key):
    """When the fourth standalone quarter is unavailable use FY + YTD − prior YTD.

    The comparative YTD figure must be in the current filing itself. A later
    filing, revised annual history or the following full year is not used.
    """
    n = market_panel.DURATIONS[form["fp"]]
    amount = form.get(f"v{key}_{n}_0")
    if not finite(amount):
        return None
    if n == 4:
        return amount
    if (
        not prior
        or prior["cik"] != form["cik"]
        or prior["fp"] != "FY"
        or prior["submitted"] >= form["submitted"]
        or abs((form["ending"] - prior["ending"]).days - 91 * n) > 13
    ):
        return None
    previous = prior.get(f"v{key}_4_0")
    reference = form.get(f"v{key}_{n}_1")
    if finite(previous) and finite(reference):
        return previous + amount - reference


def supplement(row, totals):
    """Keep the original standalone calculation whenever it exists."""
    if not totals or row.get("quarters", 0) < 4 or row["family"] != "business":
        return row
    additions = {k: v for k, v in totals.items() if k not in row and finite(v) and (k != "capex" or v >= 0)}
    if not additions:
        return row
    r = dict(row, **additions, cashSupplement=sorted(additions))
    sales = r.get("sales")
    cash = r.get("ocf")
    sbc = r.get("sbc")
    fcf = diff(cash, r.get("capex"))
    derived = keep(
        fcf=fcf,
        conversion=divide(cash, r.get("net")),
        sbcRate=divide(sbc, sales),
        cashMargin=divide(fcf, sales),
        afterSbc=diff(fcf, sbc),
        runway=divide(r.get("cash"), -fcf, 12) if finite(fcf) and fcf < 0 else None,
    )
    for k, v in derived.items():
        r.setdefault(k, v)
    return r


def cash_reports(enriched):
    import duckdb

    keys = [f"v{i}_{n}_{lag}" for i in market_panel.CASH.values() for n in range(1, 5) for lag in (0, 1)]
    with duckdb.connect() as db:
        results = db.execute(
            f"""SELECT adsh,cik,ending,submitted,fp,form,{",".join(keys)}
            FROM read_parquet(?) WHERE submitted BETWEEN '2020-01-01' AND ?
            ORDER BY submitted,adsh""",
            [str(enriched), dt.date.fromisoformat(max(SHEETS))],
        )
        cols = [x[0] for x in results.description]
        annual = {}
        for values in results.fetchall():
            r = dict(zip(cols, values))
            if r["fp"] not in market_panel.DURATIONS or (r["fp"] == "FY") != (r["form"] == "10-K"):
                continue
            past = annual.get(r["cik"])
            totals = {k: trailing_cash(r, past, i) for k, i in market_panel.CASH.items()}
            if r["fp"] == "FY" and (not past or past["ending"] < r["ending"]):
                annual[r["cik"]] = r
            yield r["adsh"], totals


def prepare(panel, enriched):
    reports = dict(cash_reports(enriched))
    for row in market_panel.load(panel):
        if row["filed"] > max(SHEETS):
            break
        yield supplement(row, reports.get(row["acc"]))


def seal(cohort, library):
    # Freeze the two exploratory lanes too. The reference excludes all
    # issuers whose 3-year observations had not reached the common cutoff.
    ref = market_analogs.Reference(library, cohort["day"])
    for r in cohort["obs"]:
        if r.get("wait"):
            continue
        evidence = ref.inspect(r)
        step = market_potential.stage(r, (evidence or {}).get("scale"))
        r["selection"] = keep(early=classify(r), reference=evidence, step=step)


def save(panel, enriched, folder, output):
    reference = market_analogs.load()
    quotes = DatedScreens(folder)
    registry_by_day = {d: registry(content(folder, src)) for d, src in DIRECTORIES.items()}
    digest = hashlib.sha256()
    with gzip.open(output, "wb", compresslevel=2) as f:
        for group in market_selection.freeze(
            prepare(panel, enriched), registry_by_day, quotes, range(len(quotes.days))
        ):
            seal(group, reference)
            group["sheet"] = len(quotes.sheets[group["day"]])
            rows = [x for x in group["obs"] if not x.get("wait")]
            line = json.dumps(group, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"
            digest.update(line)
            f.write(line)
            print(
                group["day"],
                len(group["obs"]),
                len(rows),
                sum("slot" in x for x in rows),
                sum(x["selection"].get("step") == "pass" for x in rows),
                flush=True,
            )
    print("Selection SHA-256", digest.hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for param in ("panel", "enriched", "folder", "output"):
        cli.add_argument(param, type=Path)
    save(**vars(cli.parse_args()))
