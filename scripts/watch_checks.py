"""Publication invariants for the watchlist. All checks are offline, without side effects."""

import datetime as dt

from watch_history import MAX_HISTORY, eligible
from watch_sources import PUBLIC_LIMIT, SEC_LIMIT, is_cik, timestamp, valid_date


def no_quotes(data):
    """A first watchlist can be completely without charts during a quote outage."""
    book = data.get("watchResearch") or {}
    market_rows = data.get("watchlist") or {}
    if not isinstance(book, dict) or book.get("version") != 1 or not isinstance(book.get("items"), dict):
        return False
    if not all(isinstance(market_rows.get(k), list) for k in ("us", "kr")):
        return False
    matched = set()
    for market, rows in market_rows.items():
        for row in rows:
            t = row.get("ticker")
            item = book["items"].get(t) or {}
            if (
                not t
                or t in matched
                or row.get("error") is not True
                or row.get("price", "absent") is not None
                or row.get("market") != market
                or item.get("ticker") != t
                or item.get("market") != market
                or not (item.get("report") or item.get("interrupted"))
            ):
                return False
            matched.add(t)
    return bool(matched) and matched == set(book["items"])


def check_item(item, prior, t, market, now):
    from watch_research import coverage, state

    def check(condition):
        if not condition:
            raise ValueError(f"{t} 관심 기업 이력·분석 확인 필요")

    start = timestamp(item.get("started"))
    check(item.get("ticker") == t and item.get("market") == market and start and start <= now)
    check(timestamp(item.get("deadline")) == start + dt.timedelta(hours=24))
    if "cik" in item:
        check(market == "us" and is_cik(item["cik"]))
    same = (
        prior.get("market") == market
        and prior.get("ticker") == t
        and prior.get("started") == item["started"]
        and not item.get("conflict")
        and not prior.get("conflict")
        and (not prior.get("cik") or prior["cik"] == item.get("cik"))
    )
    history = item.get("history", [])
    revision = item.get("revision", 0)
    check(type(revision) is int and revision >= 0 and isinstance(history, list))
    check(len(history) == min(revision, MAX_HISTORY))
    previous = now
    for i, record in enumerate(history):
        expected = revision - i if i + 1 < len(history) else 1
        at = timestamp(record.get("at"))
        check(record.get("number") == expected and at and start <= at <= previous and record.get("changes"))
        previous = at
    if same:
        # Preserve the initial observation and every unrotated revision exactly.
        old_number = prior.get("revision", 0)
        check(revision in (old_number, old_number + 1))
        existing = {x["number"]: x for x in history}
        for x in prior.get("history", []):
            if x["number"] == 1 or revision - x["number"] < MAX_HISTORY - 1:
                check(existing.get(x["number"]) == x)
        for key in ("firstReport", "firstComplete"):
            if key in prior:
                check(item.get(key) == prior[key])

    if not item.get("report"):
        check(item.get("interrupted") is True and not history and not item.get("firstReport"))
        return
    report = item["report"]
    evaluated = timestamp(item.get("evaluated"))
    check(history and history[0]["at"] == item.get("changed"))
    check(evaluated and start <= evaluated <= now and timestamp(item["changed"]) <= evaluated)
    if not item.get("interrupted"):
        check(evaluated == now)
        check(
            report.get("coverage") == coverage(report, now.date())
            and report.get("state") == state(report, item)
        )
        check(not eligible(report) or "firstReport" in item)
        check(report["state"] != "ready" or "firstComplete" in item)
    primary = timestamp(item.get("firstReport"))
    if "firstReport" in item:
        check(primary and start <= primary <= evaluated)
    if "firstComplete" in item:
        completed = timestamp(item["firstComplete"])
        check(primary and completed and primary <= completed <= evaluated)
    f = report.get("financial") or {}
    if f.get("quarters"):
        check(f.get("end") == f["quarters"][-1]["end"] and valid_date(f.get("end"), evaluated.date()))
        check(f.get("currency") == ("KRW" if market == "kr" else "USD"))
        check(not f.get("blocked") and not item.get("conflict"))
    if item.get("conflict") or f.get("blocked"):
        check(report.get("state") == "hold" and not report.get("cases") and not report.get("valuation"))


def verify(previous, current):
    old = previous.get("watchResearch") or {}
    book = current.get("watchResearch")
    if book is None and not old:
        return  # older Pages snapshots
    market_rows = current["watchlist"]
    symbols = [(r["ticker"], k) for k, v in market_rows.items() for r in v]
    when = timestamp(current["generated_at"])
    if (
        not when
        or not isinstance(book, dict)
        or book.get("version") != 1
        or timestamp(book.get("asOf")) != when
        or not isinstance(book.get("items"), dict)
        or len(symbols) != len(book["items"])
        or {s for s, _ in symbols} != set(book["items"])
    ):
        raise ValueError("관심 기업 분석 시각·목록 불일치")
    for key, limit in (("primary", SEC_LIMIT), ("public", PUBLIC_LIMIT)):
        calls = (book.get("requests") or {}).get(key)
        if type(calls) is not int or not 0 <= calls <= limit:
            raise ValueError("관심 기업 수집 한도 초과")
    for market, rows in market_rows.items():
        for row in rows:
            t = row["ticker"]
            item = book["items"][t]
            prior = (old.get("items") or {}).get(t) or {}
            expected = timestamp(row.get("addedAt")) or timestamp(prior.get("started"))
            if expected and expected <= when and expected != timestamp(item.get("started")):
                raise ValueError(f"{t} 등록 시각 변경")
            check_item(item, prior, t, market, when)
