"""Offline sensitivity check. These hindsight data must never enter candidate selection.

See docs/opportunities.md for the pinned input revisions. Only the small aggregate
report is shipped. The production collector does not need DuckDB or the archives.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

START = dt.date(2016, 12, 14)
END = dt.date(2026, 9, 30)
BASE = dt.date(2024, 12, 3)  # Public archive commit date, not an exchange effective date.
SNAPSHOT = dt.date(2026, 12, 12)
MARKETS = ("Nasdaq", "NYSE", "CBOE", "TXSE")
FORMS = {"25", "25-NSE", "25/A", "25-NSE/A"}
METADATA_SHA = "15773897d6b54f3fe211e6140a4b47c90eb060430ccee3f76f770bb89b1e804c"
BASE_SHA = "bcb86ef90b5eded21cc28984ade7f4d5930a39f01c23a312ab847a137ccd7f22"
SNAPSHOT_SHA = "d32a0bdcf3627b78ad54445932ff5a2c8b680877a2414e3cf34dae57a2f357f1"
EXITS_SHA = "2985a72aaa9d5985addfae4323dd3b61c8418bfac3f61f9229ff805e887f9316"


def normalize_cik(value):
    if not re.fullmatch(r"[0-9]{1,10}", str(value)) or int(value) == 0:
        return None
    return int(value)


def snapshot(data):
    """One issuer can have several securities, including only a preferred stock."""
    all_ids = set()
    symbols = defaultdict(set)
    for fields in data["data"]:
        row = dict(zip(data["fields"], fields, strict=True))
        cik = normalize_cik(row["cik"])
        if not cik:
            raise ValueError("Invalid snapshot CIK")
        all_ids.add(cik)
        if row["exchange"] in MARKETS:
            symbols[cik].add(row["ticker"])
    return all_ids, dict(symbols)


def archive_parts(folder):
    """Verify all years and parts before aggregating. A missing shard can bias the comparison."""
    digest = hashlib.sha256()
    groups = []
    for year in range(START.year, END.year + 1):
        files = {}
        for dataset in ("entities", "filings"):
            parts = sorted((folder / str(year)).glob(f"filings_metadata_{dataset}_part_*.parquet"))
            if not parts:
                raise ValueError(f"Missing {year} {dataset}")
            for part in parts:
                digest.update(part.relative_to(folder).as_posix().encode())
                digest.update(hashlib.sha256(part.read_bytes()).digest())
            files[dataset] = [str(p) for p in parts]
        groups.append((files["filings"], files["entities"]))
    if digest.hexdigest() != METADATA_SHA:
        raise ValueError("Incomplete or unexpected SEC metadata archive")
    return groups


def read_filings(folder):
    # The subject of an exchange-filed 25-NSE is not the filing exchange.
    # Retrieve no personal fields or documents from the historical archive.
    import duckdb

    with duckdb.connect(config={"threads": 2, "memory_limit": "1GB"}) as db:
        for files in archive_parts(folder):
            query = """
                SELECT DISTINCT f.accession, f.type, COALESCE(f.filing_date, f.confirming_copy__filing_date),
                                e.entity_role, e.entity_cik
                FROM read_parquet(?, union_by_name=true) AS f
                LEFT JOIN read_parquet(?, union_by_name=true) AS e
                  ON e.accession = f.accession
                 AND e.entity_role = CASE WHEN f.type LIKE '25-NSE%'
                                          THEN 'subject-company' ELSE 'filer' END
                WHERE f.type IN ('10-Q','25','25/A','25-NSE','25-NSE/A')
            """
            yield from db.execute(query, files).fetchall()


def index_filings(rows):
    # Keep distinct issuers for joint filings, distinct accessions for document counts.
    by_year = defaultdict(dict)
    docs, linked, invalid = set(), set(), set()
    notices = set()
    for accession, form, stamp, role, value in rows:
        if form not in FORMS and form != "10-Q":
            continue
        day = dt.date.fromisoformat(stamp)
        if not START <= day <= END:
            continue
        if not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession):
            raise ValueError("Invalid accession")
        cik = normalize_cik(value)
        if form == "10-Q":
            docs.add(accession)
            if role == "filer" and cik:
                linked.add(accession)
                year = by_year[str(day.year)]
                year[cik] = max(day, year.get(cik, day))
            else:
                invalid.add(accession)
        elif cik and role == ("subject-company" if form.startswith("25-NSE") else "filer"):
            notices.add((cik, form, day, accession.replace("-", "")))
    return by_year, notices, len(docs), len(docs - linked), len(invalid & linked)


def compare_period(issuers, all_ids, symbols, latest_notice):
    """The later security list is the counterfactual filter, never an input to replay."""
    absent = issuers.keys() - symbols.keys()
    return dict(issuers=len(issuers), matched=len(issuers) - len(absent),
                other=len(absent & all_ids), missing=len(absent - all_ids),
                laterNotice=sum(latest_notice.get(cik, dt.date.min) > issuers[cik] for cik in absent))


def ticker_owners(symbols):
    owners = defaultdict(set)
    for cik, tickers in symbols.items():
        for ticker in tickers:
            owners[ticker].add(cik)
    return owners


def compare_snapshots(old, all_ids, symbols, latest_notice):
    overlap = old.keys() & symbols.keys()
    before, after = ticker_owners(old), ticker_owners(symbols)
    # A new CIK may also reflect a reorganization. Never infer continuity or a price return.
    return dict(archived=str(BASE), **compare_period(dict.fromkeys(old, BASE), all_ids, symbols, latest_notice),
                added=len(symbols.keys() - old.keys()),
                changedSymbols=sum(old[cik].isdisjoint(symbols[cik]) for cik in overlap),
                changedIssuers=sum(before[t].isdisjoint(after[t]) for t in before.keys() & after.keys()))


def check_exits(rows, notices, symbols):
    """Count sample records, not unique CIKs. A matching notice is not an exit price."""
    totals = dict(rows=0, noCIK=0, noForm=0, outside=0, unmatched=0, verified=0,
                  absentIssuer=0, otherSymbol=0, samePair=0)
    owners = ticker_owners(symbols)
    reused = []
    for row in rows:
        totals["rows"] += 1
        cik = normalize_cik(row["cik"])
        if not cik:
            totals["noCIK"] += 1
            continue
        if not row["form25_date"] or not row["form25_url"]:
            totals["noForm"] += 1
            continue
        day = dt.date.fromisoformat(row["form25_date"])
        if not START <= day <= END:
            totals["outside"] += 1
            continue
        match = re.fullmatch(r"https://www\.sec\.gov/Archives/edgar/data/(\d+)/(\d{18})/", row["form25_url"])
        if (not match or normalize_cik(match[1]) != cik
                or (cik, row["form25_type"], day, match[2]) not in notices):
            totals["unmatched"] += 1
            continue
        totals["verified"] += 1
        ticker = row["symbol"]
        if cik not in symbols:
            totals["absentIssuer"] += 1
        elif ticker not in symbols[cik]:
            totals["otherSymbol"] += 1
        else:
            totals["samePair"] += 1
        if owners[ticker] and cik not in owners[ticker]:
            reused.append(dict(ticker=ticker, old=cik, current=sorted(owners[ticker]),
                               filed=str(day), accession=match[2]))
    return dict(totals, reused=reused)


def report(filings, historical, tickers, exits):
    years, notices, docs, unlinked, partial = index_filings(filings)
    all_ids, symbols = snapshot(tickers)
    _, old = snapshot(historical)
    latest_notice = {}
    for cik, form, day, _ in notices:
        if form in ("25", "25-NSE"):
            latest_notice[cik] = max(day, latest_notice.get(cik, day))
    combined = {}
    for year in sorted(years):
        combined.update(years[year])
    periods = {y: compare_period(years[y], all_ids, symbols, latest_notice) for y in sorted(years)}
    return dict(start=str(START), end=str(END), snapshot=str(SNAPSHOT), markets=list(MARKETS),
                snapshotIssuers=len(symbols), documents=docs, unlinked=unlinked, partial=partial,
                listings=compare_snapshots(old, all_ids, symbols, latest_notice),
                total=compare_period(combined, all_ids, symbols, latest_notice), years=periods,
                exits=check_exits(exits, notices, symbols))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", type=Path, help="SEC Filing Metadata data directory")
    parser.add_argument("historical", type=Path, help="2024 company_tickers_exchange.json")
    parser.add_argument("snapshot", type=Path, help="2026 company_tickers_exchange.json")
    parser.add_argument("exits", type=Path, help="Quotelinks delisted_companies.csv")
    args = parser.parse_args()
    for path, expected in [(args.historical, BASE_SHA), (args.snapshot, SNAPSHOT_SHA), (args.exits, EXITS_SHA)]:
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unexpected snapshot version: {path.name}")
    with args.exits.open(encoding="utf-8-sig", newline="") as f:
        result = report(read_filings(args.metadata), json.loads(args.historical.read_text(encoding="utf-8")),
                        json.loads(args.snapshot.read_text(encoding="utf-8")), csv.DictReader(f))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
