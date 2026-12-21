"""Replay the live year-end matcher against filed amounts from the local XBRL library.

PYTHONPATH=scripts python tests/verify_guidance.py path/to/library
No network requests. This checks the matching logic, not API availability.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import filing_library
import management_review
import research_receipts


def verify(folder):
    count = Counter()
    for key, history in management_review.HISTORY.items():
        ticker = history["t"]
        path = folder / (ticker + ".tar.gz")
        symbol, data = filing_library.series(path if path.exists() else folder / (key + ".tar.gz"),
                                              cumulative=True)
        if str(data["cik"]) != key or ticker != symbol:
            raise ValueError(f"{ticker} issuer mismatch")
        # Project the dated XBRL facts onto the two fields used by the live
        # SEC submissions and companyfacts readers. No prices or forecasts.
        reports, usd = defaultdict(list), defaultdict(list)
        for r in data["rows"]:
            if "year" not in r and "nine" not in r:
                continue
            kind, form = ("year", "10-K") if "year" in r else ("nine", "10-Q")
            reports[r["end"]].append((r["filed"], r["acc"], form))
            tag, value, start = r[kind]
            usd[filing_library.REVENUE[tag]].append(dict(form=form, start=start, end=r["end"],
                accn=r["acc"], filed=r["filed"], val=value))
        gaap = {tag: {"units": {"USD": items}} for tag, items in usd.items()}
        facts = dict(cik=data["cik"], facts={"us-gaap": gaap})
        actuals = {}
        for r in data["rows"]:
            if "year" not in r:
                continue
            row = dict(t=ticker, cik=data["cik"], tag=filing_library.REVENUE[r["year"][0]],
                       end=r["end"], acc=r["acc"])
            actuals[r["end"]] = research_receipts.close_year(row, reports, r["end"], facts)
            count["10-K"] += 1
        for kind in ("quarter", "year"):
            for end, saved in history.get(kind, {}).get("reported", {}).items():
                if kind == "quarter" and len(saved) != 4:
                    continue
                if actuals.get(end, {}).get(kind+"Reports") != saved:
                    raise ValueError(f"{ticker} {end} {kind} amount, date or accession mismatch")
                count[kind] += 1
        count["issuers"] += 1
    if not count["year"] or not count["quarter"]:
        raise ValueError("no comparable year-end filings")
    print(dict(count))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    verify(parser.parse_args().folder)
