"""Retain the first observation of final picks. Never backdate a later approval."""
import datetime as dt
import json
import os
from pathlib import Path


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
    rows = review.get("results", [])
    connected = isinstance(data.get("discoveries"), list)
    if connected and rows and all(r.get("status") and r["status"] != "수집 실패" for r in rows):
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
        fields = ("ticker", "acc", "sector", "source", "date", "reason", "counter",
                  "valuation", "invalidate", "edge", "bottleneck", "cause", "recovery")
        picks.append({"seen": date, **{k: p[k] for k in fields if k in p}})
        seen.add(p["ticker"])
    log[week] = dict(days=sorted(days), incomplete=sorted(incomplete), picks=picks)


if __name__=="__main__":
    path=Path("site/data/dashboard.json")
    prev=Path(os.environ["RUNNER_TEMP"])/"prev.json"
    data=json.loads(path.read_text())
    # Enrichment may finish after midnight. Use the same KST date as daily_review.
    record(data, json.loads(prev.read_text()) if prev.exists() else {},
           dt.date.fromisoformat(data["reviewDay"]))
    data["replay"]=json.loads(Path(__file__).with_name("replay_summary.json").read_text())
    data["replay"]["cases"]=json.loads(Path(__file__).with_name("industry_cases.json").read_text())
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")))
    tmp.replace(path)
