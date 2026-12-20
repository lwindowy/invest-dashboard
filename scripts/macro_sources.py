"""Official keyless alternatives for published US rates and seasonally adjusted BLS series."""
import datetime as dt
import math
import re
from zoneinfo import ZoneInfo

from lxml import etree
import pandas as pd
import requests

AGENT = "invest-dashboard/1.0 (https://github.com/lwindowy/invest-dashboard)"
TREASURY = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
MATURITIES = {"DGS1MO": "BC_1MONTH", "DGS3MO": "BC_3MONTH", "DGS6MO": "BC_6MONTH",
              **{f"DGS{y}": f"BC_{y}YEAR" for y in (1, 2, 3, 5, 7, 10, 20, 30)}}
SPREADS = {"T10Y2Y": "DGS2", "T10Y3M": "DGS3MO"}
BLS = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
# Same frequency, units and seasonal adjustment as the FRED inputs, before transforms.
SERIES = {"CUSR0000SA0": "CPIAUCSL", "CUSR0000SA0L1E": "CPILFESL",
          "CES0000000001": "PAYEMS", "LNS14000000": "UNRATE"}


def yield_table(content, year, today):
    if len(content) > 6_000_000 or b"<!DOCTYPE" in content.upper():
        raise ValueError("미 재무부 응답 형식 확인 필요")
    doc = etree.fromstring(content, etree.XMLParser(resolve_entities=False, no_network=True))
    out = {}
    for entry in doc.iter("{*}properties"):
        values = {etree.QName(el).localname: el.text for el in entry if isinstance(el.tag, str)}
        date = dt.date.fromisoformat(values["NEW_DATE"][:10])
        if date.year != year or date > today or date in out:
            raise ValueError("미 재무부 기준일 확인 필요")
        rates = {k: float(values[v]) for k, v in MATURITIES.items() if values.get(v)}
        if any(not math.isfinite(x) for x in rates.values()):
            raise ValueError("미 재무부 금리 확인 필요")
        for sid, short in SPREADS.items():
            if short in rates and "DGS10" in rates:
                rates[sid] = round(rates["DGS10"] - rates[short], 4)
        if rates:
            out[date] = rates
    return out


def treasury(today):
    rows = {}
    for year in range(today.year, today.year - 3, -1):
        res = requests.get(TREASURY, params={"data": "daily_treasury_yield_curve",
                           "field_tdr_date_value": year}, headers={"User-Agent": AGENT},
                           allow_redirects=False, timeout=10)
        res.raise_for_status()
        if res.status_code != 200:
            raise ValueError("미 재무부 응답 확인 필요")
        recent = yield_table(res.content, year, today)
        if not recent and (today - dt.date(year, 1, 1)).days > 7:
            raise ValueError("미 재무부 연간 자료 없음")
        rows.update(recent)
        if len(rows) >= 280:
            break
    table = pd.DataFrame.from_dict(rows, orient="index").sort_index()
    table.index = pd.to_datetime(table.index)
    return {sid: table[sid].dropna() for sid in table}


def labor_rows(doc, today):
    if doc.get("status") != "REQUEST_SUCCEEDED":
        raise ValueError("미 노동통계국 요청 실패")
    out = {}
    for series in doc["Results"]["series"]:
        key = SERIES.get(series["seriesID"])
        if not key or key in out:
            raise ValueError("미 노동통계국 시계열 확인 필요")
        rows = {}
        for r in series["data"]:
            if not re.fullmatch(r"M(0[1-9]|1[012])", r["period"]):
                continue  # M13 is an annual average
            date = dt.date(int(r["year"]), int(r["period"][1:]), 1)
            if date in rows or date > today:
                raise ValueError("미 노동통계국 날짜 확인 필요")
            if r["value"] in ("-", ".", ""):
                continue
            value = float(r["value"])
            if not math.isfinite(value) or value < 0:
                raise ValueError("미 노동통계국 값 확인 필요")
            rows[str(date)] = value
        if len(rows) >= 15:
            out[key] = rows
    if not out:
        raise ValueError("미 노동통계국 비교 기간 부족")
    return out


def labor(ctx):
    # Limit public requests even across jobs. Recheck after the 8:30 ET release window.
    now = dt.datetime.now(ZoneInfo("America/New_York"))
    slot = str(now.date()) + ("-am" if (now.hour, now.minute) < (8, 35) else "-pm")
    last = (ctx.get("prev") or {}).get("blsCache") or {}
    if last.get("slot") == slot and isinstance(last.get("series"), dict):
        ctx["blsCache"] = last
    else:
        ctx["blsCache"] = {"slot": slot, "series": {}}
        res = requests.post(BLS, json={"seriesid": list(SERIES), "startyear": str(now.year - 5),
                            "endyear": str(now.year)}, headers={"User-Agent": AGENT},
                            timeout=12, allow_redirects=False)
        res.raise_for_status()
        if res.status_code != 200:
            raise ValueError("미 노동통계국 응답 확인 필요")
        ctx["blsCache"]["series"] = labor_rows(res.json(), ctx["today"])
    out = {}
    for key, rows in ctx["blsCache"]["series"].items():
        if key not in SERIES.values() or len(rows) < 15:
            continue
        values = pd.Series(rows, dtype=float).sort_index()
        values.index = pd.to_datetime(values.index, format="%Y-%m-%d")
        if values.index.is_unique and values.map(math.isfinite).all():
            out[key] = values
    return out


def supplement(ctx, wanted, warn):
    """Do not splice series. Compare spreads on the same observation date from one source."""
    have = ctx["fred"]
    sources = ctx["alternate"] = {}
    today = ctx["today"]
    for name, keys, fn, max_age in (
            ("미국 재무부", set(MATURITIES) | set(SPREADS), lambda: treasury(today), 7),
            ("미국 노동통계국", set(SERIES.values()), lambda: labor(ctx), 75)):
        needed = (set(wanted) & keys) - have.keys()
        if not needed:
            continue
        try:
            recovered = fn()
            for sid in sorted(needed & recovered.keys()):
                values = recovered[sid]
                if len(values) < 2:
                    continue
                date = values.index[-1].date()
                if not 0 <= (today - date).days <= max_age or str(date) < ctx["minimum"].get(sid, ""):
                    continue
                if sid == "PAYEMS" and any(a + pd.DateOffset(months=1) != b
                                            for a, b in zip(values.index[-3:-1], values.index[-2:])):
                    continue
                have[sid] = values
                sources[sid] = name
            if name == "미국 재무부" and needed & MATURITIES.keys():
                # A curve is meaningful only if all tenors share the same calendar and provider.
                ctx["treasury_curve"] = recovered
        except Exception as exc:
            warn(name + " 보완", type(exc).__name__)
