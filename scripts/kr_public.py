"""Optional read-only Korean public data. Only curated fields leave this workflow step."""
import datetime as dt
import json
import math
import os
import re
import time
from pathlib import Path

import urllib.parse
import urllib.request

RATE = "kr_base_rate"
ECOS = "한국은행 ECOS"
ECOS_URL = "https://ecos.bok.or.kr/api/StatisticSearch"
KST = dt.timezone(dt.timedelta(hours=9))
CHIPS = {"kr_chip_value": ("403Y001", "한국 반도체 수출금액지수"),
         "kr_chip_volume": ("403Y002", "한국 반도체 수출물량지수")}
DART = "https://opendart.fss.or.kr/api"
CORPS = {"005930.KS": "00126380", "000660.KS": "00164779"}
ACCOUNTS = {"매출액": "sales", "영업이익": "operating", "영업이익(손실)": "operating",
            "당기순이익": "net", "당기순이익(손실)": "net"}


def get_json(url, params=None):
    # Both APIs transmit credentials in the request. Never log the URL or exception text.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.build_opener(NoRedirect).open(url, timeout=10) as response:
        return json.load(response)


def parse_rates(payload, start, today):
    table = payload["StatisticSearch"]
    rows = table["row"]
    if not rows or len(rows) != int(table["list_total_count"]):
        raise ValueError("ECOS row count")
    days = {}
    for r in rows:
        if (r["STAT_CODE"] != "722Y001" or r["ITEM_CODE1"] != "0101000" or
                r["UNIT_NAME"] != "연%" or not re.fullmatch(r"[0-9]{8}", r["TIME"])):
            raise ValueError("ECOS series")
        date = dt.datetime.strptime(r["TIME"], "%Y%m%d").date()
        value = float(r["DATA_VALUE"])
        if date in days or not start <= date <= today or not math.isfinite(value):
            raise ValueError("ECOS date or value")
        days[date] = value
    if len(days) < 2 or (today - max(days)).days > 7:
        raise ValueError("ECOS coverage")
    dates = sorted(days)
    return dict(dates=[str(d) for d in dates], values=[days[d] for d in dates])


def fetch_rate(key, today, get=get_json):
    start = today - dt.timedelta(days=365)
    path = f"{ECOS_URL}/{key}/json/kr/1/366/722Y001/D/{start:%Y%m%d}/{today:%Y%m%d}/0101000"
    return parse_rates(get(path), start, today)


def same_series(old, prior):
    if not old or not isinstance(prior, dict):
        return False
    dates, values = prior.get("dates"), prior.get("values")
    if not isinstance(dates, list) or not isinstance(values, list) or not len(dates) == len(values) >= 2:
        return False
    try:
        days = [dt.date.fromisoformat(d) for d in dates]
        return (days == sorted(set(days)) and dates[-1] == old.get("asof") and
                values[-1] == old.get("value") and all(math.isfinite(v) for v in values))
    except (TypeError, ValueError):
        return False


def update_rate(data, history, previous, old_history, today, key, get=get_json):
    manual = data["series"].get(RATE)
    if not manual:
        return
    old = previous.get("series", {}).get(RATE, {})
    if old.get("source") != ECOS or not old.get("asof") or old["asof"] < (manual.get("asof") or ""):
        old = {}
    if not key and not old:
        return
    # Only a matching chart may accompany a reused rate. Metadata from the manual
    # input is not evidence of an API observation.
    prior = old_history.get(RATE)
    intact = same_series(old, prior)
    if key and intact and old.get("checked") == str(today) and not old.get("stale"):
        data["series"][RATE] = dict(old, chart=True)
        history[RATE] = prior
        return
    try:
        if not key or not re.fullmatch("[A-Za-z0-9_-]+", key):
            raise ValueError()
        chart = fetch_rate(key, today, get)
        if chart["dates"][-1] < max(old.get("asof", ""), manual.get("asof") or ""):
            raise ValueError()
    except Exception:
        if key:
            data["errors"].append(dict(where=ECOS, message="기준금리 갱신 실패 · 권한과 원본 시점을 확인하세요."))
        if old:
            data["series"][RATE] = dict(old, stale=True, chart=intact)
            if intact:
                history[RATE] = prior
        return
    values = chart["values"]
    latest = values[-1]
    previous_rate = next((r for r in reversed(values) if r != latest), None)
    diff = None if previous_rate is None else round(latest - previous_rate, 4)
    meta = {k: manual[k] for k in ("name", "unit", "decimals", "change", "diff_unit", "diff_decimals", "help") if k in manual}
    data["series"][RATE] = dict(**meta, value=latest, prev=previous_rate, diff=diff, change_pct=None,
                                source=ECOS, asof=chart["dates"][-1], checked=str(today),
                                spark=values[-63:], chart=True,
                                note="직전 금리 대비" if diff is not None else "조회 기간 내 변동 없음")
    history[RATE] = chart


def parse_chips(payload, code, start, end):
    table = payload["StatisticSearch"]
    if len(table["row"]) != int(table["list_total_count"]):
        raise ValueError("ECOS incomplete")
    months = {}
    for r in table["row"]:
        if (r["STAT_CODE"] != code or r["ITEM_CODE1"] != "3091AA" or r["ITEM_NAME1"] != "반도체" or
                r["UNIT_NAME"] != "2020=100" or not re.fullmatch("[0-9]{6}", r["TIME"])):
            raise ValueError("ECOS export index")
        month = dt.datetime.strptime(r["TIME"], "%Y%m").date()
        value = float(r["DATA_VALUE"])
        if month in months or not start <= month <= end or not math.isfinite(value) or value <= 0:
            raise ValueError("ECOS month or value")
        months[month] = value
    return months


def fetch_chips(key, today, get):
    # Only complete calendar months. Use the same span for both indices.
    end = (today.replace(day=1) - dt.timedelta(days=1)).replace(day=1)
    start = today.replace(year=today.year - 5, day=1)
    points = {}
    for sid, (code, _) in CHIPS.items():
        url = f"{ECOS_URL}/{key}/json/kr/1/60/{code}/M/{start:%Y%m}/{end:%Y%m}/3091AA"
        points[sid] = parse_chips(get(url), code, start, end)
    dates = sorted(set.intersection(*(set(rows) for rows in points.values())))
    if len(dates) < 13 or (end - dates[-1]).days > 62:
        raise ValueError("ECOS export coverage")
    for a, b in zip(dates, dates[1:]):
        if (b.year - a.year)*12 + b.month - a.month != 1:
            raise ValueError("ECOS missing month")
    return {sid: dict(dates=list(map(str, dates)), values=[rows[d] for d in dates])
            for sid, rows in points.items()}


def update_chips(data, history, previous, old_history, today, key, get=get_json):
    old = {k: previous.get("series", {}).get(k) or {} for k in CHIPS}
    if not all(row.get("source") == ECOS and row.get("asof") and row.get("value") is not None
               for row in old.values()) or len({r["asof"] for r in old.values()}) != 1:
        old = {}
    if not key and not old:
        return
    intact = old and all(same_series(old[k], old_history.get(k)) for k in old)
    cached = intact and key and all(r.get("checked") == str(today) and not r.get("stale") for r in old.values())
    charts = None
    if key and not cached:
        try:
            if not re.fullmatch("[A-Za-z0-9_-]+", key):
                raise ValueError()
            charts = fetch_chips(key, today, get)
            if any(charts[k]["dates"][-1] < row["asof"] for k, row in old.items()):
                raise ValueError()
        except Exception:
            charts = None
            data["errors"].append(dict(where=ECOS, message="반도체 수출금액·물량지수 갱신 실패"))
    if not charts:
        for k, prior in old.items():
            data["series"][k] = dict(prior, chart=bool(intact))
            if not cached:
                data["series"][k]["stale"] = True
            if intact:
                history[k] = old_history[k]
        return
    for sid, chart in charts.items():
        values = chart["values"]
        date = dt.date.fromisoformat(chart["dates"][-1])
        latest, previous_year = values[-1], values[-13]
        data["series"][sid] = dict(name=CHIPS[sid][1], value=latest, prev=previous_year,
            change_pct=round((latest / previous_year - 1)*100, 2), decimals=2, unit="",
            asof=str(date), period=f"{date.year}년 {date.month}월", checked=str(today), source=ECOS,
            spark=values[-36:], chart=True, note="전년 동월 대비 · 2020=100")
        history[sid] = chart


def dart_date(value):
    if not re.fullmatch("[0-9]{8}", value):
        raise ValueError("DART date")
    return dt.datetime.strptime(value, "%Y%m%d").date()


def directory_codes(blob, symbols):
    """Read the OpenDART company-code archive in memory. Reject ambiguous stock-code mappings."""
    import io
    import zipfile
    import xml.etree.ElementTree as ET

    if not blob or len(blob) > 12_000_000:
        raise ValueError("DART directory size")
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        members = archive.infolist()
        if (
            len(members) != 1
            or members[0].filename.upper() != "CORPCODE.XML"
            or members[0].file_size > 80_000_000
        ):
            raise ValueError("DART directory archive")
        raw = archive.read(members[0])
    if b"\0" in raw or re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
        raise ValueError("DART directory declaration")
    wanted = {s[:6] for s in symbols if re.fullmatch(r"[0-9]{6}\.K[SQ]", s)}
    found = {}
    for _, node in ET.iterparse(io.BytesIO(raw), events=("end",)):
        if node.tag != "list":
            continue
        stock = (node.findtext("stock_code") or "").strip()
        code = (node.findtext("corp_code") or "").strip()
        if stock in wanted and re.fullmatch("[0-9]{8}", code):
            found.setdefault(stock, set()).add(code)
        node.clear()
    return {s: next(iter(found[s[:6]])) for s in symbols if len(found.get(s[:6], [])) == 1}


def company_codes(key, symbols):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    url = DART + "/corpCode.xml?" + urllib.parse.urlencode(dict(crtfc_key=key))
    with urllib.request.build_opener(NoRedirect).open(url, timeout=12) as response:
        return directory_codes(response.read(12_000_001), symbols)


def issuer_map(data, previous, instant, key, lookup):
    """Never expose the API key, raw XML or URL. Keep public codes only for watched symbols."""
    tickers = {
        s["ticker"]
        for s in data.get("watchlist", {}).get("kr", [])
        if re.fullmatch(r"[0-9]{6}\.K[SQ]", s["ticker"])
    }
    unknown = tickers - set(CORPS)
    mapping = dict(CORPS)
    if not unknown or lookup is None:
        return mapping
    prior = previous.get("dartDirectory") or {}
    codes = {
        s: v
        for s, v in prior.get("codes", {}).items()
        if s in unknown and isinstance(v, str) and re.fullmatch(r"[0-9]{8}", v)
    }
    newer = unknown - set(prior.get("symbols", []))
    status = dict(
        codes=codes, symbols=sorted(unknown), attempt=prior.get("attempt"), checked=prior.get("checked")
    )
    try:
        last = dt.datetime.fromisoformat(prior["attempt"])
        elapsed = instant - last
        complete = len(codes) == len(unknown) and prior.get("checked") == prior["attempt"]
        recent = dt.timedelta(0) <= elapsed < dt.timedelta(hours=24 if complete else 3)
    except (ValueError, TypeError, KeyError):
        recent = False
    if key and (newer or not recent):
        status["attempt"] = instant.isoformat(timespec="minutes")
        try:
            response = lookup(key, unknown)
            codes = {
                s: v
                for s, v in response.items()
                if s in unknown and isinstance(v, str) and re.fullmatch(r"[0-9]{8}", v)
            }
            status.update(codes=codes, checked=status["attempt"])
        except Exception:
            data["errors"].append(dict(where="DART 고유번호", message="상장사 목록 확인 대기"))
    data["dartDirectory"] = status
    mapping.update(codes)
    return mapping


def filings(payload, ticker, start, today, corp=None):
    if payload["status"] == "013":
        return []
    rows = payload.get("list") or []
    if payload["status"] != "000" or not rows or len(rows) != int(payload["total_count"]):
        raise ValueError("DART status or incomplete page")
    result = {}
    for row in rows:
        receipt = row["rcept_no"]
        date = dart_date(row["rcept_dt"])
        title = row["report_nm"].strip()
        # An identifier can predate the public filing. Never use it as the event date.
        if (
            row["corp_code"] != (corp or CORPS[ticker])
            or row["stock_code"] != ticker[:6]
            or row["corp_cls"] != ("K" if ticker.endswith(".KQ") else "Y")
            or not re.fullmatch("[0-9]{14}", receipt)
            or dart_date(receipt[:8]) > date
            or not start <= date <= today
            or not title
            or receipt in result
        ):
            raise ValueError("DART filing")
        result[receipt] = dict(date=str(date), receipt=receipt, title=title)
    return sorted(result.values(), key=lambda r: (r["date"], r["receipt"]), reverse=True)


def latest_annual(periodic, today):
    reports = []
    for row in periodic:
        match = re.fullmatch(r"(?:\[[^]]+\]\s*)*사업보고서\s*\(([0-9]{4})\.12\)", row["title"])
        if match:
            year = int(match[1])
            if year >= dt.date.fromisoformat(row["date"]).year:
                raise ValueError("DART fiscal year")
            reports.append(dict(row, year=year))
    # An amendment to an older year cannot replace a more recent fiscal year.
    if not reports or max(r["year"] for r in reports) < today.year - 2:
        raise ValueError("DART missing annual filing")
    return max(reports, key=lambda r: (r["year"], r["date"], r["receipt"]))


def statements(payload, ticker, report, corp=None):
    if payload["status"] != "000":
        raise ValueError("DART annual status")
    table = [dict(year=report["year"] - i) for i in range(3)]
    for row in payload["list"]:
        if row["fs_div"] != "CFS" or row["sj_div"] not in ("IS", "CIS"):
            continue
        field = ACCOUNTS.get(row["account_nm"].replace(" ", ""))
        if not field:
            continue
        if (
            row["corp_code"] != (corp or CORPS[ticker])
            or row["stock_code"] != ticker[:6]
            or row["bsns_year"] != str(report["year"])
            or row["reprt_code"] != "11011"
            or row["rcept_no"] != report["receipt"]
            or row["currency"] != "KRW"
        ):
            raise ValueError("DART filing mismatch")
        for target, prefix in zip(table, ("thstrm", "frmtrm", "bfefrmtrm")):
            year = target["year"]
            period = row[prefix + "_dt"].replace(" ", "")
            amount = row[prefix + "_amount"].strip()
            if period != f"{year}.01.01~{year}.12.31" or not re.fullmatch(
                r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", amount
            ):
                raise ValueError("DART period or amount")
            value = int(amount.replace(",", ""))
            if abs(value) > 2**53 - 1 or target.setdefault(field, value) != value:
                raise ValueError("DART conflicting amount")
    if any(not {"sales", "operating", "net"} <= r.keys() for r in table):
        raise ValueError("DART incomplete income statement")
    return dict(report, rows=table)


def fetch_dart(key, ticker, instant, old, get, corp=None):
    today = instant.date()
    args = dict(crtfc_key=key, corp_code=corp or CORPS[ticker])

    def listing(category, days):
        start = today - dt.timedelta(days=days - 1)
        params = dict(
            args,
            bgn_de=start.strftime("%Y%m%d"),
            end_de=today.strftime("%Y%m%d"),
            last_reprt_at="N",
            pblntf_ty=category,
            page_no=1,
            page_count=100,
            sort="date",
            sort_mth="desc",
        )
        return filings(get(DART + "/list.json", params), ticker, start, today, corp)

    periodic = listing("A", 730)
    try:
        report = latest_annual(periodic, today)
    except ValueError:
        # A recent IPO or non-December filer can have current filings
        # before a comparable three-year December statement exists.
        if not periodic:
            raise
        report = None
    if old.get("periodic") and periodic[0]["date"] < old["periodic"][0]["date"]:
        raise ValueError("DART older listing")
    info = dict(checked=instant.isoformat(timespec="minutes"), periodic=periodic[:8], corp=args["corp_code"])
    try:
        info["material"] = listing("B", 30)
    except Exception:
        info["material"] = None
    annual = old.get("annual") or {}
    if not report:
        info["annual"] = None
    elif annual.get("receipt") == report["receipt"] and annual.get("year") == report["year"]:
        info["annual"] = annual
    else:
        try:
            params = dict(args, bsns_year=str(report["year"]), reprt_code="11011")
            info["annual"] = statements(get(DART + "/fnlttSinglAcnt.json", params), ticker, report, corp)
        except Exception:
            info["annual"] = None
    return info


def update_dart(data, previous, instant, key, get=get_json, lookup=None):
    instant = instant.astimezone(KST)
    key = key if key and re.fullmatch("[A-Za-z0-9_-]+", key) else None
    until = time.monotonic() + 40
    known = issuer_map(data, previous, instant, key, lookup)
    attempted = 0

    def priority(stock):
        info = previous.get("dart", {}).get(stock["ticker"]) or {}
        return info.get("attempt") or info.get("checked") or ""

    for stock in sorted(data.get("watchlist", {}).get("kr", []), key=priority):
        ticker = stock["ticker"]
        if ticker not in known:
            continue
        old = previous.get("dart", {}).get(ticker, {})
        if old.get("corp", CORPS.get(ticker)) != known[ticker]:
            old = {}
        current_registration = (data.get("watchResearch") or {}).get("items", {}).get(ticker, {})
        prior_registration = (previous.get("watchResearch") or {}).get("items", {}).get(ticker, {})
        if prior_registration and prior_registration.get("started") != current_registration.get("started"):
            old = {}
        if not key:
            if old:
                data.setdefault("dart", {})[ticker] = dict(old, stale=True)
            continue
        target = data.setdefault("dart", {})
        if old and not old.get("stale"):
            try:
                elapsed = instant - dt.datetime.fromisoformat(old["checked"])
                if dt.timedelta() <= elapsed < dt.timedelta(hours=6):
                    target[ticker] = old
                    continue
            except (KeyError, TypeError, ValueError):
                pass
        if attempted >= 4 or time.monotonic() >= until:
            if old:
                target[ticker] = dict(old, stale=True)
            continue
        attempted += 1
        try:
            info = fetch_dart(key, ticker, instant, old, get, known[ticker])
            target[ticker] = info
            if info["material"] is not None and info["annual"]:
                continue
            message = "공시 일부 또는 연결재무 확인 대기"
        except Exception:
            target[ticker] = dict(
                old, stale=True, corp=known[ticker], attempt=instant.isoformat(timespec="minutes")
            )
            message = "정기공시 갱신 실패"
        data["errors"].append(dict(where="DART " + ticker, message=message))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    temp.replace(path)


def process(folder, temp):
    path = folder / "dashboard.json"
    data = read(path)
    history = read(folder / "history.json")
    previous = read(temp / "prev.json") if (temp / "prev.json").exists() else {}
    old_history = {}
    if (temp / "history.json").exists():
        try:
            old_history = read(temp / "history.json")
        except (OSError, ValueError):
            pass
    instant = dt.datetime.fromisoformat(data["generated_at"]).astimezone(KST)
    for update in (update_rate, update_chips):
        update(data, history, previous, old_history if isinstance(old_history, dict) else {},
               instant.date(), os.environ.get("ECOS_API_KEY"))
    update_dart(data, previous, instant, os.environ.get("DART_API_KEY"), lookup=company_codes)
    write(folder / "history.json", history)
    write(path, data)


if __name__ == "__main__":
    process(Path("site/data"), Path(os.environ["RUNNER_TEMP"]))
