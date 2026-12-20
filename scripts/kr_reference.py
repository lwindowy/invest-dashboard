"""Cross-check public DART listings against two local daily archives. No downloads or returns."""
import argparse
import collections
import csv
import datetime as dt
import json
import math
import re
from pathlib import Path

from kr_public import CORPS, filings

REPORT = re.compile(r"^(?:\[[^]]+\]\s*)*(?:(?:반기|분기|사업)보고서\s*\([0-9]{4}\.[0-9]{2}\)|주요사항보고서)")
DAY = dt.timedelta(days=1)


def jsonl(path):
    with path.open(encoding="utf-8-sig") as f:
        return [json.loads(line) for line in f if line.strip()]


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(line for line in f if not line.startswith("#")))


def quotes(rows, ticker, first, last, *, primary):
    result = {}
    for r in rows:
        d = dt.date.fromisoformat(r["date" if primary else "Date"])
        if not first <= d <= last:
            continue
        if d in result:
            raise ValueError(f"{d} duplicate quote")
        if primary:
            if (r["market"] != "KOSPI" or r["code"] != ticker[:6] or r["assetType"] != "STOCK" or
                    r.get("source_status") != "OBSERVED" or r.get("source_valid") is not True):
                raise ValueError(f"{d} identity or observation")
            pair = r["close"], r["volume"]
        else:
            # The CSV filename identifies the security. This source alone cannot prove its identity.
            pair = float(r["Close"]), float(r["Volume"])
        if any(type(v) not in (float, int) or not math.isfinite(v) or v <= 0 or int(v) != v for v in pair):
            raise ValueError(f"{d} price or volume")
        result[d] = tuple(map(int, pair))
    return result


def crosscheck(rows, ticker, first, last, holidays, a, b):
    if first >= last:
        raise ValueError("start must precede end")
    selected = [r for r in rows if first.strftime("%Y%m%d") <= r["rcept_dt"] <= last.strftime("%Y%m%d")]
    reports = filings(dict(status="000", total_count=len(selected), list=selected), ticker, first, last)
    sessions = {}
    for offset in range((last - first).days + 1):
        day = first + DAY * offset
        if day.weekday() >= 5 or day in holidays:
            if day in a or day in b:
                raise ValueError(f"{day} calendar conflict")
            continue
        if day not in a or day not in b:
            sessions[day] = "missing"
        elif a[day][0] != b[day][0]:
            sessions[day] = "price"
        elif a[day][1] != b[day][1]:
            sessions[day] = "volume"
        else:
            sessions[day] = "match"
    observations = []
    for r in reports:
        if not REPORT.match(r["title"]):
            continue
        filed = dt.date.fromisoformat(r["date"])
        target = next((d for d in sessions if d > filed), None)
        status = sessions.get(target, "outside")
        item = dict(**r, observed=target.isoformat() if target else None, status=status)
        if status == "match":
            item.update(close=a[target][0], volume=a[target][1])
        observations.append(item)
    return {"ticker": ticker, "from": str(first), "through": str(last),
            "sessions": dict(collections.Counter(sessions.values())),
            "filings": dict(collections.Counter(r["status"] for r in observations)),
            "uniqueDates": len({r["date"] for r in observations}), "observations": observations}


def compare_chart(report, chart):
    dates, closes = chart["dates"], chart["close"]
    if len(dates) != len(closes) or dates != sorted(set(dates)):
        raise ValueError("invalid chart")
    result = collections.Counter()
    for item in report["observations"]:
        if item["status"] != "match":
            result["unresolved"] += 1
            continue
        index = next((i for i, day in enumerate(dates) if item["date"] < day <= report["through"]), None)
        if index is None or item["date"] < dates[0]:
            result["outside"] += 1
            continue
        item["chartDate"], item["chartClose"] = dates[index], closes[index]
        if item["observed"] != dates[index]:
            result["date"] += 1
        elif item["close"] != closes[index]:
            result["price"] += 1
        else:
            result["match"] += 1
    return dict(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticker", choices=CORPS, required=True)
    parser.add_argument("--start", type=dt.date.fromisoformat, required=True)
    parser.add_argument("--through", type=dt.date.fromisoformat, required=True)
    for arg in ("filings", "holidays", "primary", "compare"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--dashboard", type=Path, help="Optional dashboard snapshot with Yahoo closes")
    parser.add_argument("--revised", type=Path, help="Later copy of the same primary feed")
    x = parser.parse_args()
    a = quotes(jsonl(x.primary), x.ticker, x.start, x.through, primary=True)
    if x.revised:
        later = quotes(jsonl(x.revised), x.ticker, x.start, x.through, primary=True)
        changes = [str(d) for d, pair in later.items() if pair != a.get(d)]
        a.update(later)
    b = quotes(csv_rows(x.compare), x.ticker, x.start, x.through, primary=False)
    holidays = {dt.date.fromisoformat(r["date"]) for r in csv_rows(x.holidays)}
    report = crosscheck(jsonl(x.filings), x.ticker, x.start, x.through, holidays, a, b)
    if x.dashboard:
        stock = json.loads(x.dashboard.read_text(encoding="utf-8"))["stocks"][x.ticker]
        report["chart"] = compare_chart(report, stock["chart"])
    if x.revised:
        report["revised"] = changes
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
