"""Per-registration research queue and first publication. Run after the regular decision path."""
import argparse
import datetime as dt
import json
from pathlib import Path

import watch_sources as sources
import watch_numbers as numbers
from review_prices import recent

KST = dt.timezone(dt.timedelta(hours=9))


def documents(item, data, today):
    """The main SEC list can be newer than the last optional request."""
    t = item["ticker"]
    listing = ((data.get("sec") or {}).get("companies") or {}).get(t) or {}
    feed = item.get("feed") or {}
    docs = {x["acc"]:x for x in sources.cached_events(t,item.get("cik"),listing,today)} if item.get("cik") else {}
    for x in feed.get("docs",[]):
        if sources.valid_date(x.get("date"),today,450) and sources.archive_link(item.get("cik"),x["acc"],x.get("url")):
            docs[x["acc"]] = x
    return sorted(docs.values(),key=lambda x:(x["date"],x["acc"]),reverse=True)


def coverage(note):
    picture = note["financial"]
    last = (picture.get("quarters") or [{}])[-1]
    return dict(quarter="growth" in last, cash="fcf" in last, years=bool(picture.get("capital")),
                shares="perGrowth" in last, value=bool(note.get("valuation")),
                filings=bool(note.get("filings")), profile=bool(note.get("profile")))


def analyze(item, data, fin, rows, now):
    t = item["ticker"]
    stock = (data.get("stocks") or {}).get(t) or {}
    if stock.get("ticker") != t or stock.get("market") != item["market"]:
        stock = {}
    today = now.date()
    row = rows.get(t,{})
    if row.get("cik") != item.get("cik") or row.get("scopeConflict"):
        row = {}
    docs = [] if item.get("conflict") else documents(item,data,today)
    company = (fin.get("companies") or {}).get(t) or {}
    view = dict(item,feed=dict(item.get("feed", {}),docs=docs))
    picture = numbers.financials(view, stock, company, fin.get("fetched"),today)
    if row and row.get("end") == picture.get("end") and picture.get("quarters") and row.get("sales") is not None:
        if row["sales"] != picture["quarters"][-1]["revenue"]:
            picture["mismatch"] = True
    pending = sources.current_document(docs).get("end","")
    if pending > (picture.get("end") or ""):
        picture["newer"] = pending
    note = dict(financial=picture, valuation=numbers.valuation(stock,picture,row,today),
                filings=docs[:10], scanned=bool(row), profile=(stock.get("profile") or {}).get("updated"))
    note["coverage"] = coverage(note)
    if picture.get("blocked") or item.get("conflict"):
        note["state"] = "hold"
    elif not picture.get("quarters"):
        note["state"] = "waiting"
    elif (picture.get("aged") or picture.get("newer") or picture.get("mismatch")
          or not all(note["coverage"].values())):
        note["state"] = "partial"
    else:
        note["state"] = "ready"
    return note


def publish(item, note, now):
    if note["state"] in ("partial","ready") and not note["financial"].get("aged"):
        item.setdefault("firstReport",sources.iso(now))
    if note["state"] == "ready":
        item.setdefault("firstComplete",sources.iso(now))
    item.update(report=note, evaluated=sources.iso(now))
    item.pop("interrupted",None)


def build(config, prev, data, fin, scan, *, read=sources.public_file, direct=True, warn=None):
    now = sources.timestamp(data["generated_at"]).astimezone(KST)
    rows = {r["t"]:r for r in scan.get("rows",[])} if scan.get("generated_at") == data["generated_at"] else {}
    previous = (prev or {}).get("watchResearch") or {}
    result = sources.collect(config,previous,data,fin,rows,now,read,direct)
    for t,item in result["items"].items():
        try:
            note = analyze(item,data,fin,rows,now)
            publish(item,note,now)
        except Exception as exc:
            # A new issuer cannot inherit another company's analysis. A local
            # parser failure should not destroy the last successful version.
            item["interrupted"] = True
            if warn:
                warn(f"관심 기업 분석 {t}",type(exc).__name__)
    return result


def replay(folder, online=False):
    """Use a copy of a Pages snapshot. No alerts, no public decisions and no local personal data."""
    def load(name):
        path = folder/(name+".json")
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    def offline(*_):
        raise TimeoutError()
    data = load("dashboard")
    config = {"watchlist":data["watchlist"]}
    data["watchResearch"] = build(config,data,data,load("financials"),load("industry-scan"),
                                  read=sources.public_file if online else offline,direct=False,warn=print)
    path = folder/"dashboard.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")),encoding="utf-8")
    temp.replace(path)
    return data["watchResearch"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder",type=Path,required=True)
    parser.add_argument("--public",action="store_true",help="also request the public filing dataset")
    args = parser.parse_args()
    result = replay(args.folder,args.public)
    for t,item in result["items"].items():
        note = item.get("report") or {}
        print(t,note.get("state"), note.get("financial",{}).get("end"),sum(note.get("coverage",{}).values()))
