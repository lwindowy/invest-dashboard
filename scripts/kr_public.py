"""Optional read-only Korean public data. Only curated fields leave this workflow step."""
import datetime as dt
import json
import math
import os
import re
from pathlib import Path

import urllib.parse
import urllib.request

RATE = "kr_base_rate"
ECOS = "한국은행 ECOS"
ECOS_URL = "https://ecos.bok.or.kr/api/StatisticSearch"
KST = dt.timezone(dt.timedelta(hours=9))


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
    intact = False
    if old and isinstance(prior, dict):
        dates, values = prior.get("dates"), prior.get("values")
        if isinstance(dates, list) and isinstance(values, list) and len(dates) == len(values) >= 2:
            try:
                days = [dt.date.fromisoformat(d) for d in dates]
                intact = (days == sorted(set(days)) and dates[-1] == old["asof"] and
                          values[-1] == old["value"] and all(math.isfinite(v) for v in values))
            except (TypeError, ValueError):
                pass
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
    today = dt.datetime.fromisoformat(data["generated_at"]).astimezone(KST).date()
    update_rate(data, history, previous, old_history if isinstance(old_history, dict) else {},
                today, os.environ.get("ECOS_API_KEY"))
    write(folder / "history.json", history)
    write(path, data)


if __name__ == "__main__":
    process(Path("site/data"), Path(os.environ["RUNNER_TEMP"]))
