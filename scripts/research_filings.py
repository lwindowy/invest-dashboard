"""Validate the optional 90-day SEC event index against each issuer's 10-Q."""
import argparse
import datetime as dt
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

SOURCE = "loosygoosie/sec-dataset@c4fbf13862a0907897e81cba9492f90d017fcc3e/data/events_recent.json"
ITEMS = {"1.03": "파산·법정관리", "3.01": "상장유지 관련 통지", "4.01": "감사인 변경",
         "4.02": "기존 재무제표 신뢰 철회", "5.02": "임원·이사 변동 또는 보상",
         "2.03": "중대한 채무 부담", "3.02": "미등록 증권 판매", "5.07": "주주총회 표결 결과"}


def accession(doc):
    url = doc.get("url") or ""
    prefix = f'https://www.sec.gov/Archives/edgar/data/{doc["cik"]}/'
    if not url.startswith(prefix):
        return
    path = url[len(prefix):].split("/")
    if len(path) != 2 or not re.fullmatch(r"\d{18}", path[0]):
        return
    seq = path[0]
    return seq[:10] + "-" + seq[10:12] + "-" + seq[12:]


def index(filings, snapshot):
    if filings.get("days") != 90:
        raise ValueError("unsupported index")
    generated = dt.datetime.fromisoformat(filings["generated_utc"]).date()
    groups = defaultdict(list)
    for doc in filings["rows"]:
        if not 0 <= (generated - dt.date.fromisoformat(doc["date"])).days <= 90:
            raise ValueError("event date outside snapshot")
        if (acc := accession(doc)):
            groups[doc["cik"]].append((acc, doc))

    rows = []
    for r in sorted(snapshot["rows"], key=lambda x: x["cik"]):
        records = groups[r["cik"]]
        anchors = [d for acc, d in records if acc == r["acc"] and d["form"] == "10-Q"
                   and d["period"] == r["end"] and r["end"] <= d["date"] and r["t"] in d["tickers"]]
        if len(anchors) != 1:
            continue
        observed = {}
        for acc, doc in records:
            if doc["form"] not in ("8-K", "8-K/A") or r["t"] not in doc["tickers"]:
                continue
            items = sorted(set(doc["items"]) & ITEMS.keys())
            if items:
                observed[acc] = [doc["date"], acc, doc["form"], items]
        rows.append(dict(cik=r["cik"], acc=r["acc"], filed=anchors[0]["date"],
                         events=sorted(observed.values(), reverse=True)))
    return str(generated), rows


def verify_receipts(filings, reference):
    """Require the original issuer, period, accession AND submission date for every supplement.

    A security may have changed symbols. Its 10-Q can still confirm these
    numeric facts. The stricter symbol check in index() gates any event display.
    """
    receipts = Counter((d["cik"], accession(d), d["date"], d["period"])
                       for d in filings["rows"] if d["form"] == "10-Q")
    for item in reference:
        key = (item["cik"], item["acc"], item["filed"], item["end"])
        if receipts[key] != 1:
            raise ValueError(f'inconsistent quarterly receipt for {item["cik"]}')


def proxy_links(rows, directories, generated):
    """Attach a dated filer link only. It cannot establish compensation or the current proxy."""
    import research_pay
    latest = {}
    cutoff = dt.date.fromisoformat(generated)
    for path in directories:
        for cik, (filed, acc, form) in research_pay.proxies(path).items():
            if 0 <= (cutoff - dt.date.fromisoformat(filed)).days <= 450:
                latest[cik] = max(latest.get(cik, ()), (filed, form, acc))
    for row in rows:
        if row["cik"] in latest:
            date, form, acc = latest[row["cik"]]
            row["proxy"] = dict(date=date, form=form, acc=acc)


def run(filings, snapshot, reference, output, metadata=None):
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))
    documents = read(filings)
    date, rows = index(documents, read(snapshot))
    verify_receipts(documents, read(reference))
    if metadata:
        proxy_links(rows, metadata, date)
        print(sum("proxy" in r for r in rows), "dated proxy filing links")
    body = ",\n".join(json.dumps(r, separators=(",", ":")) for r in rows)
    output.write_text('{"generated":"' + date + '","rows":[\n' + body + "\n]}\n", encoding="utf-8")
    print(len(rows), "anchored issuers,", sum(len(r["events"]) for r in rows), "events")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("filings", "snapshot", "reference", "output"):
        parser.add_argument("--" + k, required=True, type=Path)
    parser.add_argument("--metadata", type=Path, nargs="+", help="archived SEC yearly filing metadata directories")
    args = parser.parse_args()
    run(args.filings, args.snapshot, args.reference, args.output, args.metadata)
