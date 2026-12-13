"""Trace awards separately from cash outlays. No inference of supplier revenue."""
import datetime as dt
import json
import math
import html
import os
import re
from pathlib import Path
from urllib.request import Request, urlopen
from industry_sources import TOPICS, KST

API = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
TYPES = {"contract":["A","B","C","D"],"grant":["02","03","04","05"]}


def query(kind,index,day):
    start=day-dt.timedelta(days=180)
    return dict(filters=dict(keywords=[TOPICS[index][0]],award_type_codes=TYPES[kind],
                             time_period=[dict(start_date=str(start),end_date=str(day))]),
                fields=["Award ID","Recipient Name","Award Amount","Total Outlays","Description",
                        "Awarding Agency","Start Date","End Date"],
                page=1,limit=15,sort="Award Amount",order="desc")


def request(body):
    endpoint="https://api.grants.gov/v1/api/search2" if "oppStatuses" in body else API
    req=Request(endpoint,json.dumps(body).encode(),{"Content-Type":"application/json"})
    with urlopen(req,timeout=18) as response:
        return json.load(response)


def amount(x):
    return x if type(x) in (int,float) and math.isfinite(x) else None


def digest(payload,index,day,prior):
    older={a["id"]:a for a in prior.get("items",[])}
    items={}
    for row in payload["results"]:
        key=row.get("generated_internal_id") or ""
        desc=" ".join((row.get("Description") or "").split())
        match=re.search(r"\b(?:"+TOPICS[index][1]+r")\b",desc,re.I)
        if not match or not re.fullmatch(r"(?:CONT|ASST)_[A-Za-z0-9_.-]+",key) or key in items:
            continue
        paid=amount(row.get("Total Outlays"))
        old=older.get(key,{}).get("paid")
        change=round(paid-old,2) if old is not None and paid is not None else None
        items[key]=dict(id=key,agency=row.get("Awarding Agency") or "기관 미확인",
                        recipient=row.get("Recipient Name") or "수령처 미확인",
                        award=amount(row.get("Award Amount")),paid=paid,change=change,
                        start=row.get("Start Date"),description=desc[:400],keyword=match.group(),
                        url="https://www.usaspending.gov/award/"+key)
    return dict(date=str(day),previous=prior.get("date"),items=list(items.values())[:5])


def opportunities(payload,index,day):
    if payload.get("errorcode")!=0:
        raise ValueError("grant query")
    rows=[]
    for entry in payload["data"]["oppHits"]:
        ident=str(entry["id"])
        title=html.unescape(entry["title"])
        if not ident.isdigit() or not re.search(r"\b(?:"+TOPICS[index][1]+r")\b",title,re.I):
            continue
        if entry["oppStatus"] not in ("forecasted","posted"):
            continue
        deadline=entry.get("closeDate")
        if deadline:
            try:
                deadline=dt.datetime.strptime(deadline,"%m/%d/%Y").date()
                if deadline<day:
                    continue
            except ValueError:
                deadline=None
        rows.append(dict(title=title[:200],deadline=str(deadline) if deadline else None,
                         status=entry["oppStatus"],url="https://www.grants.gov/search-results-detail/"+ident))
    return dict(date=str(day),items=rows[:3])


def investment(capex):
    companies=capex.get("companies",[])
    keys=[key for c in companies for key in c["quarters"] if re.fullmatch(r"\d\d\.\d\d",key)]
    if not keys:
        return None
    latest=max(keys)
    earlier=f"{int(latest[:2])-1:02d}"+latest[2:]
    rows=[]
    for c in companies:
        new,old=[amount(c["quarters"].get(k)) for k in (latest,earlier)]
        if new is not None and old is not None and new>=0 and old>0:
            rows.append(dict(t=c["ticker"],current=new,prior=old,delta=new-old))
    if not rows:
        return None
    return dict(period=latest,prior=earlier,rows=sorted(rows,key=lambda r:-r["delta"]),
                delta=sum(r["delta"] for r in rows),up=sum(r["delta"]>0 for r in rows),
                date=capex.get("fetched"))


def update(data,previous,day,get=request):
    groups=data.get("sectors",[])
    if len(groups)!=len(TOPICS):
        return
    prior={s["name"]:s.get("funding",{}) for s in previous.get("sectors",[])}
    for group in groups:
        group["funding"]=prior.get(group["name"],{}).copy()
    data["investment"]=investment(data.get("capex") or {})
    active=data.get("dailyReview",{}).get("index",0)
    for offset in range(len(groups)):
        i=(active+offset)%len(groups)
        group=groups[i]["funding"]
        if group.get("attempt")==str(day):
            continue
        group["attempt"]=str(day)
        group["term"]=TOPICS[i][0]
        try:
            response=get(dict(keyword=group["term"],oppStatuses="forecasted|posted",rows=10,startRecordNum=0))
            group["calls"]=opportunities(response,i,day)
        except Exception as exc:
            print("Grants.gov",type(exc).__name__)
            group["calls"]=dict(group.get("calls",{}),error=True)
        for kind in TYPES:
            prev=group.get(kind,{})
            try:
                group[kind]=digest(get(query(kind,i,day)),i,day,prev)
            except Exception as e:
                print("USAspending",kind,i,type(e).__name__)
                group[kind]=dict(prev,error=True)
        break


if __name__=="__main__":
    path=Path("site/data/dashboard.json")
    prev=Path(os.environ["RUNNER_TEMP"])/"prev.json"
    data=json.loads(path.read_text())
    update(data,json.loads(prev.read_text()) if prev.exists() else {},dt.datetime.now(KST).date())
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False))
    tmp.replace(path)
