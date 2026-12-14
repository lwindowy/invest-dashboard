"""Retain the first observation of final picks. Never backdate a later approval."""
import datetime as dt
import json
import os
from pathlib import Path

def record(data,previous,day):
    log=data["weeklyAudit"]=previous.get("weeklyAudit",{}).copy()
    review=data.get("dailyReview",{})
    if review.get("paused") or review.get("date")!=str(day) or not review.get("results"):
        return
    week=str(day-dt.timedelta(days=day.weekday()))
    slot=log.setdefault(week,dict(days=[],picks=[]))
    if str(day) not in slot["days"]:
        slot["days"].append(str(day))
    for p in data.get("discoveries",[]):
        if len(slot["picks"])>=3 or any(x["ticker"]==p["ticker"] for x in slot["picks"]):
            continue
        if p.get("status")=="approved" and week<=p["date"]<=str(day):
            slot["picks"].append(dict(ticker=p["ticker"],seen=str(day),acc=p["acc"],
                                      sector=p["sector"],source=p["source"]))

if __name__=="__main__":
    path=Path("site/data/dashboard.json")
    prev=Path(os.environ["RUNNER_TEMP"])/"prev.json"
    data=json.loads(path.read_text())
    record(data,json.loads(prev.read_text()) if prev.exists() else {},dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date())
    data["replay"]=json.loads(Path(__file__).with_name("replay_summary.json").read_text())
    data["replay"]["cases"]=json.loads(Path(__file__).with_name("industry_cases.json").read_text())
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")))
    tmp.replace(path)
