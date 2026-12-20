"""Public Launch Library 2 metadata. One page per refresh window, never a launch result."""
import datetime as dt
import uuid

import requests

URL = "https://ll.thespacedevs.com/2.3.0/launches/upcoming/"
KST = dt.timezone(dt.timedelta(hours=9))
STATUS = {"Go for Launch": "발사 예정", "To Be Confirmed": "확인 중"}


def fetch():
    response = requests.get(URL, params={"limit": 50, "mode": "list", "hide_recent_previous": "true"},
                            headers={"User-Agent": "invest-dashboard/1.0 (https://github.com/lwindowy/invest-dashboard)"},
                            timeout=10, allow_redirects=False)
    response.raise_for_status()
    return response.json()


def instant(value):
    date = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if date.tzinfo is None:
        raise ValueError("launch time has no offset")
    return date.astimezone(KST)


def parse(payload, now):
    results = payload["results"]
    if not isinstance(results, list) or len(results) > 50 or int(payload["count"]) < len(results):
        raise ValueError("launch list")
    if not results and payload["count"]:
        raise ValueError("partial page")
    items = {}
    for row in results:
        status = STATUS.get((row.get("status") or {}).get("name"))
        precision = (row.get("net_precision") or {}).get("name")
        if not status or precision not in ("Second", "Minute", "Hour"):
            continue
        start = instant(row["net"])
        if not now < start <= now + dt.timedelta(days=30):
            continue
        key = str(uuid.UUID(row["id"]))
        name = " ".join(row["name"].split())
        if not name or key in items:
            raise ValueError("invalid or duplicate launch")
        clock = start.strftime("%H시대") if precision == "Hour" else start.strftime("%H:%M")
        items[key] = dict(id=key, title=name[:180], date=str(start.date()), net=start.isoformat(),
                          local="한국 " + clock, timing=status, kind="발사", source="The Space Devs · LL2")
    return sorted(items.values(), key=lambda row: (row["net"], row["id"]))


def update(previous, now, warn, get=fetch):
    now = now.astimezone(KST)
    stamp = now.isoformat(timespec="seconds")
    old = previous.get("launches") or {}
    recent = {}
    try:
        age = now - instant(old["checked"])
        if dt.timedelta() <= age < dt.timedelta(hours=24):
            recent = {"checked": old["checked"], "rows": [r for r in old["rows"] if instant(r["net"]) > now]}
            if not old.get("stale") and age < dt.timedelta(hours=6):
                return recent
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    # A failed attempt must not trigger another request in the same hour.
    if old.get("stale") and old.get("attempted"):
        try:
            if dt.timedelta() <= now - instant(old["attempted"]) < dt.timedelta(hours=1):
                return dict(recent, attempted=old["attempted"], stale=True)
        except (AttributeError, TypeError, ValueError):
            pass
    try:
        return dict(checked=stamp, rows=parse(get(), now))
    except Exception:
        warn("우주 발사 일정", "Launch Library 2 응답과 시각을 확인하세요.")
        return dict(recent, attempted=stamp, stale=True)
