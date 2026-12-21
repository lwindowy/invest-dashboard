"""Read-only alternatives when EDGAR is unavailable.

Two independent lanes: watchlist quarterly statements from the existing
Yahoo request, and a limited public re-publication of the EDGAR submissions
index and quarterly facts. Neither feeds the universe, gates, prices or alerts.
"""
import argparse
import datetime as dt
import json
import math
import re
import time
from collections import defaultdict
from pathlib import Path

import requests

from management_guidance import ISSUERS
from research_filings import ITEMS, accession
from review_prices import SYMBOL, recent

BASE = "https://raw.githubusercontent.com/loosygoosie/sec-dataset/main/data/"
MAX_REQUESTS = 18
MAX_SECONDS = 30
MAX_AGE = 150
ACC = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")


def number(n):
    return n if type(n) in (int, float) and abs(n) < 1e17 and math.isfinite(n) and (not n or abs(n) >= .01) else None


def day(s):
    return dt.date.fromisoformat(s) if isinstance(s, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", s) else None


def period_gap(a, b):
    return (day(a) - day(b)).days


def metrics(q, sales, op):
    value, profit = number(q.get(sales)), number(q.get(op))
    if value is None or value < 0:
        return None
    return dict(sales=value, op=profit, margin=round(profit/value*100, 2) if profit is not None and value else None)


def quarterly(rows, end, sales, op):
    """No summing quarters or interpolation, and no growth on mismatched year-ago periods."""
    current = rows[end]
    result = metrics(current, sales, op)
    if not result:
        return None
    result["end"] = end
    earlier = [k for k in rows if 355 <= period_gap(end, k) <= 375]
    if len(earlier) == 1:
        old = metrics(rows[earlier[0]], sales, op)
        if old and old["sales"] > 0:
            result.update(base=earlier[0], growth=round((result["sales"]/old["sales"]-1)*100, 2))
            if old["margin"] is not None and result["margin"] is not None:
                result["change"] = round(result["margin"] - old["margin"], 2)
    return result


def yahoo(fund, today):
    fetched = fund.get("fetched")
    if (fund.get("source") != "Yahoo Finance" or fund.get("currency") != "USD"
            or not recent(fetched, today, 14) or not fund.get("quarters")):
        return None
    rows = {}
    for q in fund["quarters"]:
        end = q.get("date")
        if not day(end) or end in rows or end > fetched:
            return None
        rows[end] = q
    end = max(rows)
    if not recent(end, today, MAX_AGE):
        return None
    result = quarterly(rows, end, "revenue", "op_income")
    if result:
        # The summary cash and debt dates need not be this quarter. Never net
        # them against quarterly cash flow or the SEC balance sheet.
        result.update(fetched=fetched, fcf=number(rows[end].get("fcf")), cash=number(fund.get("cash")),
                      debt=number(fund.get("debt")), retained=bool(fund.get("stale")))
    return result


def comparison(item, company, today):
    """Allow typical 52-week fiscal calendars. Always show both actual dates."""
    rows = [q for q in company.get("quarterly", []) if recent(q.get("end"), today, MAX_AGE)]
    if not rows or company.get("currency") != "USD":
        return None
    end = max(q["end"] for q in rows)
    matched = [q for q in rows if q["end"] == end]
    if len(matched) != 1:
        return None
    other = matched[0]
    gap = period_gap(item["end"], end)
    if end[:7] != item["end"][:7] or abs(gap) > 7:
        return dict(end=end, period="later" if gap > 0 else "earlier")
    actual = metrics(other, "revenue", "op_income")
    if not actual:
        return None
    actual.update(fcf=number(other.get("fcf")), end=end, period="near" if gap else "same")
    actual["different"] = [k for k in ("sales", "op", "fcf") if item.get(k) is not None
                           and actual.get(k) is not None and actual[k] != item[k]]
    return actual


def watch(data, statements, rows, prior, today):
    output = {}
    sec = data.get("sec") or {}
    for stock in (data.get("watchlist") or {}).get("us", []):
        t = stock.get("ticker")
        if not isinstance(t, str) or not SYMBOL.fullmatch(t):
            continue
        cached = prior.get(t) or {}
        company = (statements.get("companies") or {}).get(t) or {}
        filings = (sec.get("companies") or {}).get(t) or {}
        ids = {c["cik"] for c in (company, filings, rows.get(t, {})) if c.get("cik")}
        known = t in rows or any(recent(s.get("fetched"), today, 90) and c.get("cik")
                                 for s, c in ((sec, filings), (statements, company)))
        if len(ids) != 1 or not known:
            continue
        cik = ids.pop()
        if type(cik) is not int or not 0 < cik < 10**10:
            continue
        detail = (data.get("stocks") or {}).get(t) or {}
        if detail.get("ticker") != t or detail.get("market") != "us":
            continue
        try:
            item = yahoo(detail.get("fund") or {}, today)
        except (KeyError, TypeError, ValueError, AttributeError):
            item = None
        if (cached.get("cik") == cik and recent(cached.get("fetched"), today, 14)
                and recent(cached.get("end"), today, MAX_AGE)
                and (not item or (item["end"], item["fetched"]) < (cached["end"], cached["fetched"]))):
            item = dict(cached, retained=True)
        if not item:
            continue
        item.pop("official", None)
        item.update(cik=cik, retained=item["retained"] or item["fetched"] != str(today))
        if company.get("cik") == cik and recent(statements.get("fetched"), today, MAX_AGE):
            other = comparison(item, company, today)
            if other:
                item["official"] = dict(other, fetched=statements["fetched"])
        output[t] = item
    return output


def download(path, deadline):
    if path != "events_recent.json" and not re.fullmatch(r"companies/[0-9]{1,10}\.json", path):
        raise ValueError("invalid path")
    limit = 12_000_000 if path == "events_recent.json" else 500_000
    timeout = min(8, deadline - time.monotonic())
    if timeout <= 0:
        raise TimeoutError()
    with requests.get(BASE + path, timeout=timeout, stream=True, allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError("HTTP " + str(response.status_code))
        body = bytearray()
        for part in response.iter_content(64 * 1024):
            body.extend(part)
            if len(body) > limit or time.monotonic() > deadline:
                raise ValueError("response limit")
    return json.loads(body)


def index(data, rows, today):
    """Only pass known identities, dates, item codes and normalized accessions through."""
    generated = dt.datetime.fromisoformat(data["generated_utc"])
    if generated.utcoffset() != dt.timedelta(0) or generated > dt.datetime.now(dt.timezone.utc):
        raise ValueError("invalid timestamp")
    stamp = generated.date()
    if data.get("days") != 90 or not 0 <= (today - stamp).days <= 7 or not isinstance(data["rows"], list):
        raise ValueError("stale index")
    docs = defaultdict(dict)
    for doc in data["rows"]:
        if type(doc.get("cik")) is not int or not isinstance(doc.get("tickers"), list):
            raise ValueError("invalid identity")
        tickers = [t for t in doc["tickers"] if t in rows and rows[t]["cik"] == doc["cik"]]
        if not tickers:
            continue
        acc = accession(doc)
        filed, form = doc["date"], doc["form"]
        if not acc or not ACC.fullmatch(acc) or not day(filed) or not recent(filed, stamp, 90):
            raise ValueError("invalid filing")
        if form not in ("8-K", "8-K/A", "10-Q", "10-K", "10-Q/A", "10-K/A"):
            continue
        if not recent(filed, today, 90):
            continue
        period = doc.get("period") or ""
        if form.startswith("8-") and not isinstance(doc["items"], list):
            raise ValueError("invalid item list")
        codes = sorted((set(ITEMS) | {"2.02"}) & set(doc["items"])) if form.startswith("8-") else []
        for t in tickers:
            if acc in docs[t]:
                raise ValueError("duplicate accession")
            docs[t][acc] = (filed, form, period, codes)
    records, matched = {}, 0
    for t, group in docs.items():
        r = rows[t]
        anchor = group.get(r["acc"])
        verified = anchor and anchor[1] in ("10-Q", "10-K") and anchor[2] == r["end"] and r["end"] <= anchor[0]
        if anchor and not verified:
            continue
        newer, events, results = [], [], []
        for acc, (filed, form, period, codes) in group.items():
            if form.startswith("10-"):
                if not day(period) or not 0 <= period_gap(filed, period) <= MAX_AGE:
                    continue
                if period > r["end"] and not form.endswith("/A"):
                    newer.append((period, filed, form, acc))
                elif form.endswith("/A") and period >= r["end"]:
                    events.append([filed, acc, form, []])
            elif codes:
                if "2.02" in codes and t in ISSUERS and ISSUERS[t][0] == r["cik"]:
                    results.append((filed, acc, form))
                if items := [k for k in codes if k in ITEMS]:
                    events.append([filed, acc, form, items])
        # A new 10-Q can replace an anchor outside this rolling window for
        # viewing only. Never deduce a complete event history or a clean bill.
        if not verified and not newer:
            continue
        matched += 1
        if not newer and not events and not results:
            continue
        record = dict(cik=r["cik"], anchor=r["acc"], events=sorted(events, reverse=True))
        if results:
            issued, acc, form = max(results)
            record["earnings"] = dict(date=issued, acc=acc, form=form)
        if newer:
            end, filed, form, acc = max(newer)
            record["new"] = dict(end=end, date=filed, form=form, acc=acc,
                                 amended=any(v[1].endswith("/A") and v[2] == end for v in group.values())
                                 or sum(x[0] == end for x in newer) > 1)
            # Item 4.02 does not identify the affected quarter here. Hold the
            # mirror numbers until the issuer's actual non-reliance notice is read.
            if any("4.02" in e[3] for e in events):
                record["new"]["withdrawal"] = True
        records[t] = record
    if not matched or len(data["rows"]) < 1000:
        raise ValueError("insufficient index")
    return dict(asof=str(stamp), matched=matched, records=records, total=len(rows))


def extract(company, t, record, original):
    """Do not reconstruct free cash flow from reclassified mirror capex."""
    new = record["new"]
    checks = company.get("checks") or {}
    if (company.get("cik") != record["cik"] or not isinstance(company.get("tickers"), list)
            or t not in company["tickers"] or company.get("currency", "USD") != "USD"
            or new["form"] != "10-Q" or new["amended"] or new.get("withdrawal") or checks.get("reconciles") != "ok"
            or checks.get("revenue") != "ok" or checks.get("latest_quarter_end") != new["end"]
            or not 75 <= period_gap(new["end"], original["end"]) <= 105):
        return
    rows = {}
    for q in company.get("quarterly", []):
        end = q["period_end"]
        if (end in rows or not day(end) or end > new["end"]
                or q.get("filed") and (not day(q["filed"]) or not end <= q["filed"] <= new["date"])):
            return
        rows[end] = q
    q = rows.get(new["end"], {})
    base = number(rows.get(original["end"], {}).get("revenue"))
    if (q.get("form") != "10-Q" or q.get("filed") != new["date"] or base is None or base != original.get("sales")):
        return
    return quarterly(rows, new["end"], "revenue", "operating_income")


def refresh(previous, rows, today, read=download):
    prior = previous if recent(previous.get("asof"), today, 14) else {}
    if previous.get("attempt") == str(today) or not rows:
        return prior or dict(attempt=previous.get("attempt"), unavailable=True)
    deadline = time.monotonic() + MAX_SECONDS
    try:
        latest = index(read("events_recent.json", deadline), rows, today)
        if latest["asof"] < prior.get("asof", ""):
            raise ValueError("index rolled back")
        if (prior.get("total") == len(rows) and latest["matched"] < prior.get("matched", 0) * .8
                and len(rows) > 20):
            raise ValueError("index coverage fell")
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, requests.RequestException, TimeoutError):
        return dict(prior, attempt=str(today), unavailable=True)
    pending = []
    for t, record in latest["records"].items():
        new = record.get("new")
        if not new or new["form"] != "10-Q" or new["amended"] or new.get("withdrawal"):
            continue
        old = prior.get("records", {}).get(t, {})
        if (old.get("cik") == record["cik"] and old.get("anchor") == record["anchor"]
                and old.get("new") == new and old.get("quarter")):
            record["quarter"] = old["quarter"]
            if old.get("checked"):
                record["checked"] = old["checked"]
        elif 75 <= period_gap(new["end"], rows[t]["end"]) <= 105:
            pending.append((old.get("checked", ""), t))
            if old.get("checked"):
                record["checked"] = old["checked"]
    requests_made = 0
    for _, t in sorted(pending)[:MAX_REQUESTS]:
        if time.monotonic() >= deadline:
            break
        record = latest["records"][t]
        record["checked"] = str(today)
        requests_made += 1
        try:
            info = read(f'companies/{record["cik"]}.json', deadline)
            quarter = extract(info, t, record, rows[t])
            if quarter:
                record["quarter"] = quarter
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, requests.RequestException, TimeoutError):
            # A blocked, missing or malformed response never triggers a retry storm.
            break
    return dict(latest, attempt=str(today), requests=requests_made)


def build(data, statements, rows, previous, today, needed, read=download):
    result = dict(watch=watch(data, statements, rows, previous.get("watch") or {}, today))
    last = previous.get("index") or previous.get("standby") or {}
    if needed:
        result["index"] = refresh(last, rows, today, read)
    elif last.get("attempt") == str(today):
        # Same-day recovery must not trigger a second public fetch on a later failure.
        result["standby"] = last
    return result


def summary(backup):
    source = backup.get("index") or {}
    items = list(backup.get("watch", {}).values())
    records = list(source.get("records", {}).values())
    return dict(asof=source.get("asof"), unavailable=bool(source.get("unavailable")),
                matched=source.get("matched", 0), total=source.get("total", 0),
                reports=sum("new" in x for x in records), quarters=sum("quarter" in x for x in records),
                watch=len(items), updated=sum(not x["retained"] for x in items),
                conflicts=sum(bool(x.get("official", {}).get("different")) for x in items))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    args = parser.parse_args()

    def load(name):
        source = args.folder / (name + ".json")
        return json.loads(source.read_text(encoding="utf-8")) if source.exists() else {}

    import industry_scan
    data = load("dashboard")
    today = dt.date.fromisoformat(data["reviewDay"])
    universe = load("hidden")
    rows = industry_scan.context(universe, load("map"), today)[1]
    report = build(data, load("financials"), rows, data.get("filingBackup", {}), today, True)
    data["filingBackup"] = report
    data.setdefault("sourceHealth", {}).setdefault("sec", {})["backup"] = summary(report)
    print(summary(report))
    source = args.folder / "dashboard.json"
    temp = source.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    temp.replace(source)


if __name__ == "__main__":
    main()
