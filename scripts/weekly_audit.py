"""Retain the first observation of final picks. Never backdate a later approval."""
import datetime as dt
import json
import os
from pathlib import Path

import signal_study


def record(data, previous, day):
    """Keep approvals even on a partial day. Never infer picks from replay."""
    log = data["weeklyAudit"] = previous.get("weeklyAudit", {}).copy()
    review = data.get("dailyReview", {})
    date = day.isoformat()
    if review.get("paused") or review.get("date") != date:
        return

    week = (day - dt.timedelta(days=day.weekday())).isoformat()
    prior = log.get(week, {})
    days = set(prior.get("days", []))
    incomplete = set(prior.get("incomplete", []))
    picks = list(prior.get("picks", []))
    batches = prior.get("batches", {}).copy()
    rows = review.get("results", [])
    connected = isinstance(data.get("discoveries"), list)
    statuses = ("정성 검토", "조건부 검토", "보류", "자료 부족")
    failed = sum(r.get("status") not in statuses for r in rows)
    complete = connected and rows and not failed
    # Store the first complete daily summary. An incomplete batch can improve on retry.
    if date not in days and rows:
        korea = review.get("korea") or {}
        batches[date] = dict(sector=review.get("sector"), us=len(rows), failed=failed,
                             kr=len(korea.get("items", [])) if korea.get("date") == date else None,
                             review=sum(r.get("status") == "정성 검토" for r in rows),
                             conditional=sum(r.get("status") == "조건부 검토" for r in rows),
                             connected=connected)
    if complete:
        days.add(date)
        incomplete.discard(date)
    elif date not in days:
        incomplete.add(date)

    seen = {x["ticker"] for x in picks}
    for p in data.get("discoveries") or []:
        if len(picks) >= 3:
            break
        if p.get("status") != "approved" or not week <= p["date"] <= date or p["ticker"] in seen:
            continue
        # Preserve the original public evidence, even if the review changes later.
        fields = ("ticker", "acc", "cik", "sector", "source", "date", "reason", "counter",
                  "valuation", "invalidate", "edge", "bottleneck", "cause", "recovery")
        picks.append({"seen": date, **{k: p[k] for k in fields if k in p}})
        seen.add(p["ticker"])
    log[week] = dict(days=sorted(days), incomplete=sorted(incomplete), picks=picks, batches=batches)


def observation_coverage(log, start, end):
    """Only whole Monday–Sunday weeks in the replay window can be compared."""
    monday = start + dt.timedelta(days=-start.weekday() % 7)
    complete = partial = unknown = 0
    while monday + dt.timedelta(days=6) <= end:
        slot = log.get(str(monday), {})
        week = {str(monday + dt.timedelta(days=n)) for n in range(7)}
        days = week.intersection(slot.get("days", [])) - set(slot.get("incomplete", []))
        if days == week:
            complete += 1
        elif days or any(p.get("seen") in week for p in slot.get("picks", [])):
            partial += 1
        else:
            unknown += 1
        monday += dt.timedelta(days=7)
    return dict(complete=complete, partial=partial, unknown=unknown)


if __name__=="__main__":
    path=Path("site/data/dashboard.json")
    prev=Path(os.environ["RUNNER_TEMP"])/"prev.json"
    data=json.loads(path.read_text())
    # Enrichment may finish after midnight. Use the same KST date as daily_review.
    previous = json.loads(prev.read_text()) if prev.exists() else {}
    today = dt.date.fromisoformat(data["reviewDay"])
    record(data, previous, today)
    hidden = path.with_name("hidden.json")
    signal_study.record(data, previous, json.loads(hidden.read_text()) if hidden.exists() else {}, today)
    data["replay"]=json.loads(Path(__file__).with_name("replay_summary.json").read_text())
    data["replay"]["cases"]=json.loads(Path(__file__).with_name("industry_cases.json").read_text())
    replay = data["replay"]
    replay["coverage"] = json.loads(Path(__file__).with_name("us_coverage.json").read_text())
    replay["observations"] = observation_coverage(
        data["weeklyAudit"], dt.date.fromisoformat(replay["start"]), dt.date.fromisoformat(replay["end"]))
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")))
    tmp.replace(path)
