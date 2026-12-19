"""Prospective comparison on observed US reviews. No approvals or backfilled decisions."""
import datetime as dt
import math
import re

from daily_review import REVIEWABLE
from hidden import SALES

LIMIT = 3
WEEK = dt.timedelta(days=7)


def monday(day):
    return day - dt.timedelta(days=day.weekday())


def anniversary(sunday):
    try:
        return sunday.replace(year=sunday.year + 1)
    except ValueError:
        return dt.date(sunday.year + 1, 2, 28)


def filing(row, cik, today):
    """No match is meaningful only if we actually searched a dated SEC document."""
    report = row.get("annual") or {}
    checks = report.get("checks")
    url = report.get("url", "")
    if (not isinstance(checks, dict) or report.get("error") or
            not (checks or report.get("evidence")) or
            not re.fullmatch(rf"https://www\.sec\.gov/Archives/edgar/data/0*{cik}/\d{{18}}/[\w.-]+\.html?", url, re.I)):
        return {}
    try:
        filed = dt.date.fromisoformat(report["filed"])
    except (KeyError, ValueError, TypeError):
        return {}
    if filed > today:
        return {}
    return dict(filed=str(filed), url=url, execution=bool((checks.get("execution") or "").strip()))


def candidate(row, facts, today):
    sample = dict(ticker=row["ticker"], acc=row["acc"], status=row["status"])
    r = facts.get(row["acc"])
    if not r or row["ticker"] != r["t"] or row.get("cik", r["cik"]) != r["cik"]:
        return sample
    sample["cik"] = r["cik"]
    if (r.get("tag") in SALES and r.get("sales") and math.isfinite(r["sales"]) and r["sales"] > 0
            and 0 <= (today - dt.date.fromisoformat(r["end"])).days <= 150):
        sample.update(end=r["end"], tag=r["tag"], sales=r["sales"])
    sample.update(filing(row, r["cik"], today))
    return sample


def snapshot(data, prior, universe, today):
    day = str(today)
    current = data.get("dailyReview", {})
    if current.get("paused") or current.get("date") != day or not current.get("results"):
        return prior
    slot = data["weeklyAudit"].get(str(monday(today)), {})
    facts = {r["acc"]: r for r in universe.get("rows", [])}
    results = current["results"]
    eligible = [candidate(r, facts, today) for r in results if r.get("status") in REVIEWABLE]
    if prior and prior["complete"]:
        # Filing extraction runs in small batches. Only fill an unknown on its own review day.
        seen = {r["acc"]: r for r in eligible}
        updated = []
        for old in prior["eligible"]:
            row = seen.get(old["acc"], {})
            if ("execution" not in old and "execution" in row and
                    all(row.get(k) == v for k, v in old.items())):
                old = row
            updated.append(old)
        return {**prior, "eligible": updated}
    return dict(reviewed=len(results), sector=current.get("sector"), eligible=eligible,
                complete=day in slot.get("days", []) and bool(facts))


def collect_outcomes(days, previous, universe, today):
    """Keep the first comparable later frame, including zero sales and ticker changes."""
    outcomes = previous.copy()
    by_cik = {r["cik"]: r for r in universe.get("rows", [])}
    for day, batch in days.items():
        if not batch["complete"] or day >= str(today):
            continue
        for r in batch["eligible"]:
            if r["acc"] in outcomes or "sales" not in r or "execution" not in r:
                continue
            other = by_cik.get(r["cik"])
            if not other or other["tag"] != r["tag"] or other["acc"] == r["acc"]:
                continue
            end = dt.date.fromisoformat(other["end"])
            if end > today or abs((end - dt.date.fromisoformat(r["end"])).days - 365) > 10:
                continue
            if math.isfinite(other["sales"]) and other["sales"] >= 0:
                outcomes[r["acc"]] = dict(end=str(end), seen=str(today), acc=other["acc"], sales=other["sales"])
    return outcomes


def summarize(days, outcomes, today):
    """Within each closed week, take the first observation per CIK before filtering."""
    groups = {k: dict(count=0, due=0, observed=0, doubled=0) for k in ("pool", "base", "execution")}
    stats = dict(groups=groups, weeks={}, reviewed=0, eligible=0, unknown=0, duplicates=0,
                 overlap=0, complete=0, incomplete=0, mature=0)
    if not days:
        return stats
    start = monday(dt.date.fromisoformat(min(days)))
    while start <= today:
        dates = [str(start + dt.timedelta(days=i)) for i in range(7)]
        batches = [days[d] for d in dates if d in days]
        closed = start + WEEK <= today
        week = dict(days=sum(b["complete"] for b in batches), closed=closed,
                    reviewed=sum(b["reviewed"] for b in batches),
                    eligible=sum(len(b["eligible"]) for b in batches))
        stats["weeks"][str(start)] = week
        start += WEEK
        seen, pool = set(), []
        for b in batches:
            for row in b["eligible"]:
                if "cik" in row and row["cik"] in seen:
                    continue
                if "cik" in row:
                    seen.add(row["cik"])
                if "execution" in row and "sales" in row:
                    pool.append(row)
        week["duplicates"] = sum("cik" in r for b in batches for r in b["eligible"]) - len(seen)
        week["unknown"] = week["eligible"] - len(pool) - week["duplicates"]
        if not closed:
            continue
        if week["days"] < 7:
            stats["incomplete"] += 1
            continue
        stats["complete"] += 1
        for key in ("reviewed", "eligible", "unknown", "duplicates"):
            stats[key] += week[key]
        due = anniversary(dt.date.fromisoformat(dates[-1]))
        week["due"] = str(due)
        stats["mature"] += int(due <= today)
        choices = dict(pool=pool, base=pool[:LIMIT], execution=[r for r in pool if r["execution"]][:LIMIT])
        for key, rows in choices.items():
            week[key] = [r["acc"] for r in rows]
            group = groups[key]
            group["count"] += len(rows)
            if due > today:
                continue
            group["due"] += len(rows)
            for r in rows:
                if r["acc"] in outcomes:
                    group["observed"] += 1
                    group["doubled"] += int(outcomes[r["acc"]]["sales"] >= 2 * r["sales"])
        stats["overlap"] += len(set(week["base"]) & set(week["execution"]))
    return stats


def record(data, previous, universe, today):
    prior = previous.get("signalStudy", {})
    if prior.get("version", 1) != 1 or prior.get("asOf", "") > str(today):
        raise ValueError("비교 기록 버전 또는 관측일 역전 확인 필요")
    days = prior.get("days", {}).copy()
    outcomes = prior.get("outcomes", {})
    if universe.get("fetched") == str(today) and universe.get("rows"):
        current = snapshot(data, days.get(str(today)), universe, today)
        if current:
            days[str(today)] = current
        outcomes = collect_outcomes(days, outcomes, universe, today)
    data["signalStudy"] = dict(version=1, asOf=str(today), days=days, outcomes=outcomes,
                              stats=summarize(days, outcomes, today))
