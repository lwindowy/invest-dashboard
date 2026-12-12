"""거래소 상장사 중 SEC 분기 매출을 같은 기준으로 비교할 수 있는 기업."""
import datetime as dt
import json
import math
import time
import urllib.request

LIST = "https://www.sec.gov/files/company_tickers_exchange.json"
BASE = "https://data.sec.gov/api/xbrl/frames/us-gaap/{}/USD/CY{}.json"
PREVIOUS = "https://lwindowy.github.io/invest-dashboard/data/hidden.json"
SALES = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues")
OP = "OperatingIncomeLoss"


def read(url):
    time.sleep(.2)
    req = urllib.request.Request(url, headers={"User-Agent": "personal-dashboard-bot/1.0"})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)


def quarter(today):
    # 분기말 45일 경과 후 전환. 제출 초기에 일부 기업만 비교하는 문제를 줄인다.
    day = today - dt.timedelta(days=44)  # 분기말 다음 날이 새 분기 첫날
    return day.year * 4 + (day.month - 1) // 3 - 1


def label(q):
    return f"{q//4}Q{q%4+1}"


def frame(tag, q, get):
    data = get(BASE.format(tag, label(q)))
    if data["ccp"] != "CY" + label(q) or data["tag"] != tag or not data["data"]:
        raise ValueError("SEC 분기 자료 확인 필요")
    return {r["cik"]: r for r in data["data"] if math.isfinite(r["val"])}


def comparable(a, b, days):
    return all(abs((dt.date.fromisoformat(a[k])-dt.date.fromisoformat(b[k])).days-days) <= 10
               for k in ("start", "end"))


def build(today, get=read):
    q = quarter(today)
    companies = {}
    for cik, name, ticker, exchange in get(LIST)["data"]:
        if exchange in ("Nasdaq", "NYSE", "CBOE", "TXSE"):
            companies.setdefault(cik, (name, ticker, exchange))
    sales = [{i: frame(tag, q-i, get) for i in (0, 4, 1, 5)} for tag in SALES]
    op, old = frame(OP, q, get), frame(OP, q-4, get)
    rows = []
    for cik, (name, ticker, exchange) in companies.items():
        for frames in sales:
            a, b, c, d = [frames[i].get(cik) for i in (0, 4, 1, 5)]
            if a and b and a["val"] >= 0 and b["val"] > 0 and comparable(a, b, 365):
                break
        else:
            continue
        growth = round(100*(a["val"]/b["val"]-1), 2)
        prior = None
        if c and d and c["val"] >= 0 and d["val"] > 0 and comparable(c,d,365) and comparable(a,c,91):
            prior = round(100*(c["val"]/d["val"]-1), 2)

        def profit(table, revenue):
            r = table.get(cik)
            if r and (r["start"], r["end"]) == (revenue["start"], revenue["end"]):
                return r["val"]
            return None

        rows.append(dict(cik=cik, name=name, t=ticker, exchange=exchange, end=a["end"],
                         sales=a["val"], base=b["val"], growth=growth, prior=prior,
                         op=profit(op,a), old=profit(old,b), acc=a["accn"]))
    if not rows:
        raise ValueError("비교 가능한 기업 없음")
    return dict(fetched=today.isoformat(), quarter=label(q), listed=len(companies), rows=rows)


def update(folder, today, warn, reuse):
    prev = None
    if reuse:
        try:
            prev = read(PREVIOUS)
        except Exception as exc:
            warn("이전 숨은 기회 자료", exc)
    data = prev
    if not prev or prev.get("fetched") != today.isoformat():
        try:
            data = build(today)
        except Exception as exc:
            warn("숨은 기회 SEC", exc)
    if data:
        (folder / "hidden.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"),
                                                       allow_nan=False), encoding="utf-8")
