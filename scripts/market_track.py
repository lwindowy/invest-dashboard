"""Append-only monthly paper observations and in-app changes.

A snapshot refers to the exact rows available at creation. A later revision
can update tracking marks, never the membership or the recorded rationale.
Missing or ambiguous exits stay visible. No notifications leave this site.
"""

from calendar import monthrange
from copy import deepcopy
from datetime import date, timedelta

from market_basis import change, keep
from market_sources import NY
from review_prices import positive

STEPS = (6, 12, 36, 60)
BENCHMARKS = ("SPY", "QQQ")


def due(start, months):
    d = date.fromisoformat(start)
    years, month = divmod(d.month - 1 + months, 12)
    last = monthrange(d.year + years, month + 1)[1]
    return date(d.year + years, month + 1, min(d.day, last))


def snapshot(row, mode="basket"):
    case = (row.get("model", {}).get("cases") or [{}, {}])[1]
    profit = case.get("mode") == "profit"
    reference = row.get("reference", {})
    return keep(
        t=row["t"],
        cik=row["cik"],
        acc=row["acc"],
        sic=row["sic"],
        slot=row.get("slot") if mode == "basket" else None,
        turn=row.get("early", {}).get("code"),
        score=row.get("score"),
        growth=row["growth"],
        hurdle=case.get("need") if profit else None,
        gap=case.get("gap") if profit else None,
        forecast=case.get("growth") if profit else None,
        scale=reference.get("scale") if mode == "room" else None,
        reference={k: reference[k] for k in ("known", "n", "grade", "reached", "median") if k in reference},
        signals=row.get("tags", []),
        quote=row.get("price"),
    )


def advance(position, day, quote, identity, new_entry):
    if position.get("stop") or "60" in position.get("marks", {}):
        return
    pos = position
    if pos.get("asof", "") >= day:
        return
    if identity == "changed":
        pos["stop"] = "identity"
        return
    price = quote.get("price")
    if not positive(price) or not identity:
        if new_entry:
            pos["stop"] = "entry"
        else:
            pos["pending"] = day
        return
    pos.pop("pending", None)
    if new_entry:
        pos.update(start=day, entry=price, high=price, last=price, drawdown=0)
    if not pos.get("start"):
        pos["stop"] = "entry"
        return
    if not 0.56 <= price / pos["last"] <= 1.8:
        pos["stop"] = "basis"
        return
    pos["high"] = max(pos["high"], price)
    pos.update(
        last=price,
        asof=day,
        gain=round(change(price, pos["entry"]), 3),
        drawdown=round(min(pos["drawdown"], change(price, pos["high"])), 3),
    )
    for n in STEPS:
        expected = due(pos["start"], n)
        if str(expected) <= day:
            marks = pos.setdefault("marks", {})
            if str(n) not in marks:
                marks[str(n)] = (
                    dict(day=day, gain=pos["gain"], drawdown=pos["drawdown"])
                    if day <= str(expected + timedelta(days=7))
                    else dict(stop="late")
                )


def first_month(now, day, rows, mode="basket"):
    if mode == "basket":
        chosen = sorted([r for r in rows.values() if r.get("slot")], key=lambda r: r["slot"])
    elif mode == "discountTurn":
        chosen = sorted(
            [r for r in rows.values() if r.get("early", {}).get("stage") == "relative"], key=lambda r: r["cik"]
        )
    elif mode == "room":
        chosen = sorted([r for r in rows.values() if r.get("step") == "pass"], key=lambda r: r["cik"])
    else:
        raise ValueError("unknown tracking rule")
    if not chosen:
        return None
    return dict(
        created=now.isoformat(timespec="seconds"),
        observed=str(now.astimezone(NY).date()),
        reference=day,
        selected=[snapshot(x, mode) for x in chosen],
        positions={t: {} for t in (*BENCHMARKS, *(x["t"] for x in chosen))},
    )


def ledger(previous, now, day, rows, quotes, mode="basket"):
    current = str(now.astimezone(NY).date())
    if day > current or not all(positive(quotes.get(t, {}).get("price")) for t in BENCHMARKS):
        raise ValueError("paper marks missing")
    runs = deepcopy(previous)
    for tag, cohort in sorted(runs.items()):
        if day <= cohort.get("marked", cohort["observed"]):
            continue
        first = "marked" not in cohort
        if first and day > str(date.fromisoformat(cohort["observed"]) + timedelta(days=7)):
            for pos in cohort["positions"].values():
                pos["stop"] = "late"
            cohort["marked"] = day
            continue
        for t in BENCHMARKS:
            advance(cohort["positions"][t], day, quotes[t], True, first)
        for selected in cohort["selected"]:
            t = selected["t"]
            r = rows.get(t)
            identity = False
            if r and r.get("cik") != selected["cik"]:
                identity = "changed"
            elif r and r.get("reason") not in ("identity", "scale", "filing", "price", "shares"):
                identity = True
            advance(cohort["positions"][t], day, quotes.get(t, {}), identity, first)
        cohort["marked"] = day
    month = current[:7]
    if month not in runs and (record := first_month(now, day, rows, mode)):
        runs[month] = record
    return runs


def changes(previous, rows, day):
    """First run establishes a baseline. Notify once per issuer/change/day."""
    prior = previous.get("rows", {})
    events = list(previous.get("events", []))
    if not prior:
        return events
    for t in sorted(rows.keys() | prior.keys()):
        row = rows.get(t)
        old = prior.get(t)
        if old and row and old.get("cik") != row.get("cik"):
            continue
        if not old:
            old = dict(reason="absent")
        turn_before = (old.get("early") or {}).get("stage") == "relative"
        growth_before = old.get("step") == "pass"
        if not row:
            if (
                not old.get("slot")
                and old.get("status") != "candidate"
                and not turn_before
                and not growth_before
            ):
                continue
            row = dict(cik=old["cik"], reason="absent")
        before = bool(old.get("slot"))
        after = bool(row.get("slot"))
        turn_after = (row.get("early") or {}).get("stage") == "relative"
        growth_after = row.get("step") == "pass"
        changeset = []
        if before != after:
            changeset.append("entered" if after else "left")
        elif row.get("status") == "candidate" and old.get("status") != "candidate":
            changeset.append("candidate")
        elif old.get("status") == "candidate" and row.get("status") != "candidate":
            changeset.append("lost")
        if turn_before != turn_after:
            changeset.append("turn" if turn_after else "turnLost")
        if growth_before != growth_after:
            changeset.append("growth" if growth_after else "growthLost")
        if (after or turn_after or growth_after) and row.get("acc") != old.get("acc") and old.get("acc"):
            changeset.append("report")
        warnings = sorted(set(row.get("attention", ())) - set(old.get("attention", ())))
        if warnings:
            changeset.append("caution")
        for event in changeset:
            record = dict(day=day, t=t, cik=row["cik"], kind=event, reason=row["reason"], prior=old["reason"])
            if event == "caution":
                record["added"] = warnings
            if event in ("growth", "growthLost") and row.get("step"):
                record["step"] = row["step"]
            if event in ("turn", "turnLost") and row.get("early"):
                record["stage"] = row["early"]["stage"]
                record["signal"] = row["early"]["code"]
            if record not in events:
                events.append(record)
    # Keep the most recent 90 days. Position snapshots are retained separately.
    cutoff = str(date.fromisoformat(day) - timedelta(days=90))
    return [e for e in events if e["day"] >= cutoff][-600:]
