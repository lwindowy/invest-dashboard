"""Closed-period ETF creations and redemptions from public SEC Form N-PORT."""
import datetime as dt
import re
import time
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

import requests

# A single registrant can have hundreds of series. Never select by CIK or filename alone.
FUNDS = {
    "SMH": ("0001137360", "S000034411"),
    "SOXX": ("0001100663", "S000004354"),
    "LIT": ("0001432353", "S000029441"),
    "ARKK": ("0001579982", "S000042977"),
}
BASE = "https://www.sec.gov"
ACCESSION = re.compile(r"\d{10}-\d{2}-\d{6}")
HEADERS = {"User-Agent": "invest-dashboard/1.0 (https://github.com/lwindowy/invest-dashboard)"}


def browse(series):
    return BASE + "/cgi-bin/browse-edgar?" + urlencode({
        "action": "getcompany", "CIK": series, "type": "NPORT-P",
        "owner": "include", "start": 0, "count": 10, "output": "atom",
    })


def archive(cik, acc):
    return f"{BASE}/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"


def request(url):
    time.sleep(0.16)
    result = requests.get(url, headers=HEADERS, timeout=5, allow_redirects=False)
    result.raise_for_status()
    if result.status_code != 200:
        raise ValueError("예상하지 못한 SEC 응답")
    return result.content


def xml(body):
    if len(body) > 5_000_000 or b"<!DOCTYPE" in body.upper():
        raise ValueError("공시 XML 확인 필요")
    return ET.fromstring(body)


def latest(body, cik, today):
    feed = xml(body)
    if feed.findtext("{*}company-info/{*}cik") != cik:
        raise ValueError("펀드 등록인 불일치")
    entries = []
    for entry in feed.findall("{*}entry"):
        form = entry.findtext(".//{*}filing-type")
        if form not in ("NPORT-P", "NPORT-P/A"):
            continue
        acc = entry.findtext(".//{*}accession-number", "")
        filed = dt.date.fromisoformat(entry.findtext(".//{*}filing-date", ""))
        stamp = dt.datetime.fromisoformat(entry.findtext("{*}updated", ""))
        if not ACCESSION.fullmatch(acc) or not stamp.tzinfo or filed > today:
            raise ValueError("접수번호 또는 제출 시각 확인 필요")
        entries.append((stamp, acc, filed, form))
    entries.sort(reverse=True)
    # An unrelated amendment for a past quarter can follow the latest regular report.
    original = next((row for row in entries if row[-1] == "NPORT-P"), None)
    if not original:
        raise ValueError("공개 원문 없음")
    amended = [row for row in entries if row[-1] == "NPORT-P/A" and row[0] >= original[0]]
    return original, amended


def amount(value):
    try:
        n = Decimal(value or "")
    except InvalidOperation:
        raise ValueError("자금 흐름 누락") from None
    if not n.is_finite() or n < 0 or n > 10**15:
        raise ValueError("금액 또는 부호 확인 필요")
    return n


def parse(body, ticker, entry):
    cik, series = FUNDS[ticker]
    _, acc, filed, form = entry
    root = xml(body)
    if (root.findtext("{*}headerData/{*}submissionType") != form or
            root.findtext("{*}headerData/{*}isConfidential") != "false" or
            root.findtext("{*}formData/{*}genInfo/{*}regCik") != cik or
            root.findtext("{*}formData/{*}genInfo/{*}seriesId") != series):
        raise ValueError("공개 서식 또는 펀드 식별자 불일치")
    end = dt.date.fromisoformat(root.findtext("{*}formData/{*}genInfo/{*}repPdDate", ""))
    if end > filed or (end + dt.timedelta(days=1)).day != 1:
        raise ValueError("보고 기준일 확인 필요")
    start = end.replace(day=1)
    for _ in range(2):
        start = (start - dt.timedelta(days=1)).replace(day=1)
    info = root.find("{*}formData/{*}fundInfo")
    if info is None:
        raise ValueError("펀드 금액 없음")
    totals = dict.fromkeys(("sales", "redemption", "reinvestment"), Decimal(0))
    for month in (1, 2, 3):
        nodes = info.findall(f"{{*}}mon{month}Flow")
        if len(nodes) != 1:
            raise ValueError("3개월 원본이 모두 필요합니다")
        for key in totals:
            totals[key] += amount(nodes[0].get(key))
    # Reinvested distributions are not new external money. Round only after the 3-month sum.
    totals["net"] = totals["sales"] - totals["redemption"]
    return {"ticker": ticker, "series": series, "cik": cik, "acc": acc,
            "original": root.findtext("{*}headerData/{*}accessionNumber") if form.endswith("/A") else None,
            "filed": filed.isoformat(), "end": end.isoformat(), "start": start.isoformat(),
            "url": f"{archive(cik, acc)}/{acc}-index.htm",
            **{key: float(round(value, 2)) for key, value in totals.items()}}


def collect(ticker, old, today, get):
    cik, series = FUNDS[ticker]
    original, amended = latest(get(browse(series)), cik, today)
    for entry in [*amended, original]:
        acc = entry[1]
        if old and old["acc"] == acc and (not old["original"] or old["original"] == original[1]):
            return {**old, "stale": False}
        row = parse(get(f"{archive(cik, acc)}/primary_doc.xml"), ticker, entry)
        if entry[-1] == "NPORT-P/A" and row["original"] != original[1]:
            if not ACCESSION.fullmatch(row["original"] or ""):
                raise ValueError("정정 전 접수번호 누락")
            continue
        if old and (old["end"] > row["end"] or (old["end"] == row["end"] and old["filed"] > row["filed"])):
            raise ValueError("기존 보고서보다 이른 자료")
        return row


def update(previous, today, warn, get=request):
    old = previous.get("etfFlows") or {}
    date = today.isoformat()
    if old.get("attempted") == date:
        return old
    last = {r["ticker"]: r for r in old.get("rows", []) if isinstance(r, dict) and "ticker" in r}
    result = {"attempted": date, "rows": []}
    deadline = time.monotonic() + 15
    stopped = False

    def bounded(url):
        if time.monotonic() >= deadline:
            raise TimeoutError()
        return get(url)

    for ticker, (cik, series) in FUNDS.items():
        prior = last.get(ticker)
        if prior and ((prior.get("cik"), prior.get("series")) != (cik, series) or not
                      {"acc", "original", "start", "end", "filed", "checked", "sales", "redemption", "net", "reinvestment"} <= prior.keys()):
            prior = None
        if not stopped:
            try:
                row = collect(ticker, prior, today, bounded)
                result["rows"].append({**row, "checked": date, "stale": False})
                continue
            except Exception as err:
                status = getattr(getattr(err, "response", None), "status_code", None)
                stopped = status in (403, 429) or isinstance(err, (TimeoutError, requests.Timeout))
                warn("SEC N-PORT " + ticker, f"HTTP {status}" if status else type(err).__name__)
        if prior:
            result["rows"].append({**prior, "stale": True})
    return result
