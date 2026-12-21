"""거래소 상장사 중 SEC 분기 매출을 같은 기준으로 비교할 수 있는 기업."""
import csv
import io
import zipfile
import datetime as dt
import json
import math
import urllib.request
from zoneinfo import ZoneInfo

import sec
import statement_scope as scope

LIST = sec.EXCHANGE
BASE = "https://data.sec.gov/api/xbrl/frames/us-gaap/{}/USD/CY{}.json"
PREVIOUS = "https://lwindowy.github.io/invest-dashboard/data/hidden.json"
SALES = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues")
OP = "OperatingIncomeLoss"


def read(url):
    if url.startswith(("https://www.sec.gov/", "https://data.sec.gov/")):
        return sec.get(url, timeout=10).json()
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


def build(today, get=read, directory=None):
    q = quarter(today)
    companies = {}
    if directory is None:
        directory = {"asof": str(today), "items": get(LIST)["data"]}
    for cik, name, ticker, exchange in directory["items"]:
        if exchange in ("Nasdaq", "NYSE", "CBOE", "TXSE"):
            companies.setdefault(cik, (name, ticker, exchange))
    sales = [{i: frame(tag, q-i, get) for i in (0, 4, 1, 5)} for tag in SALES]
    op, old = frame(OP, q, get), frame(OP, q-4, get)
    rows = []
    for cik, (name, ticker, exchange) in companies.items():
        candidates = list(zip(SALES, sales))
        # This issuer splits AI revenue and total revenue starting in FY27.
        if cik == scope.IREN and label(q) >= "2026Q3":
            candidates.reverse()
        for tag, frames in candidates:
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
                         tag=tag, sales=a["val"], base=b["val"], growth=growth, prior=prior,
                         op=profit(op,a), old=profit(old,b), acc=a["accn"]))
        # A second, different value in this same report may reflect a segment.
        # Flag the collision rather than choosing whichever produces higher growth.
        if cik not in (scope.IREN, 1876042):
            for other, records in candidates:
                alt = records[0].get(cik)
                if (tag != other and alt and alt["accn"] == a["accn"]
                        and (alt["start"], alt["end"]) == (a["start"], a["end"])
                        and alt["val"] != a["val"]):
                    rows[-1]["scopeConflict"] = True
    if not rows:
        raise ValueError("비교 가능한 기업 없음")
    return dict(fetched=today.isoformat(), quarter=label(q), listed=len(companies), rows=rows,
                directory=directory)


def industries(data, prev, warn):
    """분기별 SEC 제출 기업 목록에서 업종만 읽고, 이미 받은 분류는 재사용한다."""
    q = data["quarter"]
    if prev and prev.get("sicQuarter") == q:
        data.update(sic=prev["sic"], sicQuarter=q)
        return
    url = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/" + q.lower() + ".zip"
    try:
        content = sec.get(url, timeout=30).content
        with zipfile.ZipFile(io.BytesIO(content)) as archive, archive.open("sub.txt") as stream:
            companies = {str(int(r["cik"])): r["sic"].zfill(4)
                         for r in csv.DictReader(io.TextIOWrapper(stream, encoding="latin1"), delimiter="\t")
                         if r["sic"].isdigit() and r["cik"].isdigit()}
        if not companies:
            raise ValueError("SEC 업종 정보 없음")
        data.update(sic=companies, sicQuarter=q)
    except Exception as exc:
        warn("SEC 업종 분류", exc)
        if prev and prev.get("sic"):
            data.update(sic=prev["sic"], sicQuarter=prev.get("sicQuarter"))


def correct_scope(data):
    # Circle 2026Q3 10-Q 손익계산서. 계약 매출에는 준비금 수익이 빠진다.
    # https://www.sec.gov/Archives/edgar/data/1876042/000187604226000311/crcl-20260930.htm
    for r in data["rows"]:
        scope.correct_frame(r)
        if r["cik"] != 1876042:
            continue
        if r["acc"] == "0001876042-26-000311":
            r.update(sales=864888000, base=739759000, tag="combined",
                     growth=round(100*(864888/739759-1), 2), prior=None)
        else:
            r.update(prior=None, tag="partial")


def previous(path, today, warn):
    if path and path.is_file():
        try:
            return validate(json.loads(path.read_text(encoding="utf-8")), today)
        except (OSError, TypeError, ValueError, KeyError) as exc:
            warn("이전 숨은 기회 파일", type(exc).__name__)
    try:
        return validate(read(PREVIOUS), today)
    except Exception as exc:
        warn("이전 숨은 기회 자료", exc)
    return None


def validate(data, today):
    if (not isinstance(data, dict) or not isinstance(data.get("rows"), list)
            or not data["rows"] or dt.date.fromisoformat(data["fetched"]) > today
            or not all(isinstance(r, dict) and type(r.get("cik")) is int
                       and r.get("t") and r.get("acc") and r.get("end") for r in data["rows"])):
        raise ValueError("SEC 비교 기업 자료 확인 필요")
    return data


def reusable_directory(prev, today):
    # Exchange membership is a separate dated source, never inferred from last quarter's revenue subset.
    directory = prev.get("directory") if prev else None
    if not isinstance(directory, dict) or prev.get("quarter") != label(quarter(today)):
        return None
    try:
        age = (today - dt.date.fromisoformat(directory["asof"])).days
        items = directory["items"]
        if (0 <= age < 7 and isinstance(items, list) and len(items) >= prev["listed"] > 0
                and all(isinstance(r, list) and len(r) == 4 and type(r[0]) is int for r in items)):
            return directory
    except (TypeError, ValueError, KeyError):
        pass
    return None


def update(folder, today, warn, reuse, previous_path=None):
    prev = previous(previous_path, today, warn) if reuse else None
    data = prev
    if (not prev or prev.get("fetched") != str(today) or prev.get("stale")
            or prev.get("quarter") != label(quarter(today)) or not prev["rows"][0].get("tag")):
        try:
            current = build(today, directory=reusable_directory(prev, today))
            if (prev and current["quarter"] == prev.get("quarter")
                    and len(current["rows"]) < .8 * len(prev["rows"])):
                raise ValueError("같은 분기 비교 기업이 20% 넘게 감소해 재확인 필요")
            data = validate(current, today)
            data["checkedAt"] = dt.datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
        except Exception as exc:
            warn("숨은 기회 SEC", exc)
            data = dict(prev, stale=True) if prev else None
    if data:
        correct_scope(data)
        if not data.get("stale"):
            industries(data, prev, warn)
        (folder / "hidden.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"),
                                                       allow_nan=False), encoding="utf-8")
    return data or {}
