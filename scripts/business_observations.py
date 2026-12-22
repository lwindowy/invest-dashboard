"""Provenance and audit of the separate, forward-only business lists."""

from datetime import datetime

import business_discovery
import market_sources
import market_track

FIELDS = ("businessLedger", "businessBase", "businessChanges", "businessRevision")


def baseline(old):
    # A rules change establishes a new comparison baseline. Keep older
    # monthly decisions, but do not call the change in methodology a move.
    if old.get("businessRevision") == business_discovery.revision():
        return old.get("businessBase")


def snapshot(rows):
    return {
        t: [r["cik"], r["business"]["id"], list(r["business"]["lanes"]), r["acc"]]
        for t, r in rows.items()
        if r["business"].get("lanes")
    }


def changes(before, after, events, date, rows):
    if before is None:
        return list(events)
    additions = []
    for ticker in sorted(set(before) | set(after)):
        old, new = before.get(ticker), after.get(ticker)
        row = rows.get(ticker)
        if old == new or old and row and old[0] != row["cik"]:
            continue
        item = dict(
            day=date, t=ticker, cik=(old or new)[0], before=old[2] if old else [], after=new[2] if new else []
        )
        b = row["business"] if row else {}
        if old and row:
            item.update(reclassified=old[1] != b["id"], filing=old[3] != row.get("acc"))
        lost = [k for k in item["before"] if k not in item["after"]]
        if lost:
            item["lost"] = {k: (b.get("stop") or b["checks"][k]) if row else "absent" for k in lost}
        if item not in events:
            additions.append(item)
    return (additions + events)[:160]


def preserve(meta, old):
    for key in FIELDS:
        if key in old:
            meta[key] = old[key]


def observe(report, meta, old, batch, history, now):
    if meta["lag"]:
        preserve(meta, old)
        return
    stats = meta["business"]
    last = old.get("business", {})
    # A feed failure must not generate a wave of exits or new positions.
    if baseline(old) is not None and stats["comparable"] < last.get("comparable", 0) * 0.75:
        raise ValueError("unusual loss of business peer coverage")
    day, rows = report["asof"], report["rows"]
    base = snapshot(rows)
    meta.update(
        businessLedger=market_track.ledger(
            old.get("businessLedger", {}), now, day, rows, batch["quotes"], "business", history=history
        ),
        businessChanges=changes(
            baseline(old),
            base,
            old.get("businessChanges", []),
            day,
            rows,
        ),
        businessBase=base,
        businessRevision=business_discovery.revision(),
    )


def upgrade(report, meta, *, allow_network):
    """Migrate the prior list even while a price is late. Never backfill an observation."""
    block = report.get("business", {})
    if (
        block.get("version") == business_discovery.VERSION
        and block.get("revision") == business_discovery.revision()
    ):
        return
    labels = market_sources.migration_labels(report["rows"]) if allow_network else {}
    meta["business"] = business_discovery.apply(report, labels=labels, previous=report)


def verify(report, meta, old):
    if meta.get("lag") or meta.get("failed"):
        if any(meta.get(k) != old.get(k) for k in FIELDS):
            raise ValueError("자료 지연 중 사업별 이력 변경")
    if not report:
        return
    rows = report["rows"]
    if meta.get("business") != business_discovery.overview(rows):
        raise ValueError("사업별 요약 불일치")
    # Recompute from filed fields and the accepted, dated industry observations.
    # This also checks all percentages, peers, lane assignments and local ranks.
    replay = dict(rows={t: dict(r) for t, r in rows.items()}, asof=report["asof"])
    business_discovery.apply(replay, previous=report)
    if replay["business"] != report["business"] or any(
        r["business"] != replay["rows"][t]["business"] for t, r in rows.items()
    ):
        raise ValueError("사업별 근거·가격 비교·순위 불일치")
    if meta.get("lag") or meta.get("failed"):
        return
    if meta["generated"] == old.get("generated") and baseline(old) is None:
        if any(meta.get(k) != old.get(k) for k in FIELDS):
            raise ValueError("분류 갱신 중 사업별 이력 변경")
        return  # A cache-only migration doesn't introduce an observation date.
    if meta.get("businessRevision") != business_discovery.revision():
        raise ValueError("사업별 분류 기준 불일치")
    base = snapshot(rows)
    expected = changes(baseline(old), base, old.get("businessChanges", []), report["asof"], rows)
    if meta.get("businessBase") != base or meta.get("businessChanges") != expected:
        raise ValueError("사업별 변경 기록 불일치")
    now = datetime.fromisoformat(report["generated"])
    month = str(now.astimezone(market_sources.NY).date())[:7]
    recorded = meta["businessLedger"]
    previous = old.get("businessLedger", {})
    new = market_track.first_month(now, report["asof"], rows, "business") if month not in previous else None
    if set(recorded) - set(previous) != ({month} if new else set()) or new and recorded.get(month) != new:
        raise ValueError("사업별 최초 선정 내역 오류")
