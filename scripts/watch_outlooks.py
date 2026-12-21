"""Evidence-only guidance for issuers outside curated disclosure templates.

Accept explicit period dates or a separately established calendar fiscal year.
No guesses from a relative phrase such as 'next quarter', adjusted earnings,
a product or segment range, currency conversion or a range without units.
"""

import calendar
import datetime as dt
import json
import re
from collections import defaultdict
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import management_guidance as known
import management_review as review
from filing_backup import period_gap
from watch_sources import archive_link, valid_date

SOURCE = Path(__file__).resolve().parents[1] / "config/watch_outlooks.json"
ORDINAL = r"(?:first|second|third|fourth)"
TIME = (
    rf"(?:(?P<explicit>(?:{ORDINAL} )?quarter|three months|(?:full[- ])?(?:fiscal )?year) ending "
    r"(?P<month>January|February|March|April|May|June|July|August|September|October|November|December) (?P<day>[0-9]{1,2}), (?P<closing>20[0-9]{2})|"
    rf"(?:(?P<ordinal>{ORDINAL}) quarter (?:of )?|Q(?P<q>[1-4]) |(?P<annual>full[- ]year|calendar year) )(?P<year>20[0-9]{{2}}))"
)
AMOUNT = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,6})(?:\.[0-9]{1,5})?"
RANGE = (
    rf"\$(?P<low>{AMOUNT})(?: (?P<first>million|billion))? (?:and|to|[-–—]) \$(?P<high>{AMOUNT}) "
    r"(?P<scale>million|billion)\b(?!\s*(?:to|and|or)?\s*\$)"
)
METRIC = (
    r"(?:(?:total|consolidated|GAAP|net) )?revenues? "
    r"(?:(?:is |are )?expected to be |to be |of )?(?:in (?:a|the) range of |between )?"
)
FORECAST = r"(?:(?:currently|now|continues to) )?(?:expects?|anticipates?) "
SUBJECT = r"(?:the company|we|management) "
PATTERNS = [
    re.compile(p, re.I)
    for p in [
        r"\bFor (?:the )?"
        + TIME
        + r",? "
        + SUBJECT
        + FORECAST
        + r"(?:(?:the following|to report):? (?:• )?)?"
        + METRIC
        + RANGE,
        r"\b(?:For (?:the )?)?"
        + TIME
        + r" (?:financial )?(?:outlook|guidance)(?: is as follows)?:? (?:• )?"
        + METRIC
        + RANGE,
        r"\b(?:Guidance|Outlook)(?: is as follows)?:? For (?:the )?" + TIME + r": (?:• )?" + METRIC + RANGE,
        r"\b" + SUBJECT + FORECAST + TIME + r" " + METRIC + RANGE,
        r"\b" + SUBJECT + FORECAST + METRIC + RANGE + r" for (?:the )?" + TIME + r"\b",
    ]
]
REJECT = re.compile(
    r"\b(?:subsidiary|segment|organic|adjusted|non-GAAP|constant currency|exclud\w*|previous(?:ly)?|prior|earlier|prior to|other than|Canadian|Australian|Singapore)\b",
    re.I,
)


def identify_period(m, calendar_filer):
    if m["explicit"]:
        month = list(x.lower() for x in calendar.month_name).index(m["month"].lower())
        end = dt.date(int(m["closing"]), month, int(m["day"]))
        return ("year" if "year" in m["explicit"].lower() else "quarter"), end
    if not calendar_filer:
        return None, None
    year = int(m["year"])
    if m["annual"]:
        return "year", dt.date(year, 12, 31)
    quarter = int(m["q"]) if m["q"] else known.ORDINALS.index(m["ordinal"].lower()) + 1
    # This date keys a numbered quarter. It is not an explicit closing day.
    return "fiscal", dt.date(year, quarter * 3, calendar.monthrange(year, quarter * 3)[1])


def extract(ticker, cik, issued, url, text, calendar_filer=False):
    if ticker in known.ISSUERS or not known.sec_link(cik, url) or not isinstance(text, str):
        return []
    try:
        day = dt.date.fromisoformat(issued)
    except (TypeError, ValueError):
        return []
    text = re.sub(r"[•◦●▪]\s*", "• ", " ".join(text[:48000].replace("\u200b", " ").split()))
    text = re.split(
        r"\b(?:Cautionary (?:Note|Statement)|Forward-Looking Statements|Safe Harbor Statement)\b",
        text,
        1,
        flags=re.I,
    )[0]
    unique = defaultdict(set)
    for pattern in PATTERNS:
        for m in pattern.finditer(text):
            try:
                kind, end = identify_period(m, calendar_filer)
            except ValueError:
                continue
            if not end or not 1 <= (end - day).days <= (400 if kind == "year" else 145):
                continue
            units = m["scale"].lower()
            if m["first"] and m["first"].lower() != units:
                continue
            lead = re.split(r"[.!?•]", text[max(0, m.start() - 75) : m.start()])[-1]
            tail = re.split(r"[.!?•]", text[m.end() : m.end() + 90])[0]
            if REJECT.search(lead) or REJECT.search(tail):
                continue
            multiple = 1000 if units == "billion" else 1
            lo, hi = (float(Decimal(m[k].replace(",", "")) * multiple) for k in ("low", "high"))
            if 0 < lo < hi < 10**7:
                unique[kind, str(end)].add((lo, hi))
    return [
        (kind, [issued, end, *next(iter(ranges)), url])
        for (kind, end), ranges in unique.items()
        if len(ranges) == 1
    ]


def calendar_basis(ends):
    annual = sorted(set(ends))
    return (
        len(annual) >= 2
        and all(s.endswith("-12-31") for s in annual[-3:])
        and int(annual[-1][:4]) - int(annual[-2][:4]) == 1
    )


def build_reference(folder, catalog, output):
    """Only accept calendar-based interpretations supported by previously filed annual reports."""
    import csv

    import filing_library as filings

    filings.verify_sources(folder, catalog)
    with catalog.open(encoding="utf-8") as f:
        sources = {x["ticker"]: x for x in csv.DictReader(f)}
    result = {}
    for path in sorted(folder.glob("*.tar.gz")):
        name, blob = next(filings.documents(path, ["manifest.json"]))
        info = filings.manifest(name, blob)
        t, cik = info["ticker"], int(info["cik"])
        source = sources[t]
        if int(source["cik"]) != cik:
            raise ValueError("catalog issuer mismatch")
        if t in known.ISSUERS:
            continue
        filings_by_date = [f for f in info["filings"] if f["form"] == "10-K" and f.get("report")]
        entries = []
        for x in filings.exhibits(path):
            issued = x["filed"]
            if x["form"] != "8-K" or issued > source["updated"] or not archive_link(cik, x["acc"], x["url"]):
                continue
            ends = [f["report"] for f in filings_by_date if f["report"] <= f["filed"] <= issued]
            for kind, row in extract(t, cik, issued, x["url"], x["text"], calendar_basis(ends)):
                entries.append([kind, *row])
        if entries:
            result[t] = dict(cik=cik, entries=sorted(entries))
    rows = [
        json.dumps(k) + ":" + json.dumps(result[k], separators=(",", ":"), allow_nan=False)
        for k in sorted(result)
    ]
    output.write_text("{\n" + ",\n".join(rows) + "\n}\n", encoding="utf-8")
    print(
        "검증 기업",
        len(sources),
        "전망 확인",
        len(result),
        "전망 수",
        sum(len(x["entries"]) for x in result.values()),
    )


@lru_cache(maxsize=1)
def library():
    return json.loads(SOURCE.read_text(encoding="utf-8")) if SOURCE.is_file() else {}


def retain(item, operations, today):
    """Issuer-bound ledger of observed promises, independent of a rolling latest release."""
    cik = item.get("cik")
    if not cik or item.get("conflict"):
        item.pop("promises", None)
        return
    queued = list(item.get("promises") or [])
    release = operations.get("release") or {}
    for g in release.get("goals", []):
        kind = "fiscal" if g.get("fiscal") else g["kind"]
        queued.append([kind, g["issued"], g["end"], g["low"], g["high"], g["url"]])
    valid = set()
    for p in queued:
        if (
            isinstance(p, list)
            and len(p) == 6
            and p[0] in ("year", "quarter", "fiscal")
            and review.valid(p[1:], p[0], today)
            and known.sec_link(cik, p[5])
            and valid_date(p[1], today, 5 * 366)
        ):
            valid.add(tuple(p))
    if valid:
        item["promises"] = [list(x) for x in sorted(valid, key=lambda p: (p[1], p[0], p[2], p[-1]))[-120:]]
    else:
        item.pop("promises", None)


def fiscal_end(nominal, company):
    """Resolve 'Qn' via a complete sequence from the prior 10-K, never via nearest date alone."""
    year, month = map(int, nominal.split("-")[:2])
    if month not in (3, 6, 9, 12):
        return nominal
    start = f"{year - 1}-12-31"
    years = [r["end"] for r in company.get("annual", []) if r["end"] <= start]
    if start not in years or not calendar_basis(years):
        return nominal
    num = month // 3
    ends = sorted(
        x["end"]
        for x in company.get("quarterly", [])
        if start < x["end"] and period_gap(x["end"], nominal) <= 7
    )
    if len(ends) != num or abs(period_gap(ends[-1], nominal)) > 7:
        return nominal
    if not all(75 <= period_gap(b, a) <= 105 for a, b in zip([start, *ends], ends)):
        return nominal
    if num == 4 and ends[-1] != nominal:
        return nominal
    return ends[-1]


def observed(item, kind, today, company=None, periods=None):
    if item.get("conflict") or not item.get("cik"):
        return []
    saved = library().get(item["ticker"]) or {}
    cik = item.get("cik")
    historic = saved.get("entries", []) if saved.get("cik") == cik and cik else []
    entries = [*historic, *(item.get("promises") or [])]
    rows = []
    for row in entries:
        if not (
            len(row) == 6
            and (row[0] == kind or kind == "quarter" and row[0] == "fiscal")
            and known.sec_link(cik, row[-1])
            and review.valid(row[1:], kind, today)
            and valid_date(row[1], today, 5 * 366)
        ):
            continue
        target = row[1:]
        if row[0] == "fiscal":
            target[1] = fiscal_end(row[2], company or {})
            if periods is not None:
                periods[(row[1], row[-1], target[1])] = row[2]
        rows.append(target)
    return rows


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--catalog", type=Path, default=SOURCE.parents[1] / "docs/filing-sources.csv")
    parser.add_argument("--output", type=Path, default=SOURCE)
    args = parser.parse_args()
    build_reference(args.folder, args.catalog, args.output)
