"""Diagnostic replay of the financial gate only. Do not infer a final selection."""
import csv
import datetime as dt
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from daily_review import decide
from hidden import SALES

START=dt.date(2016,12,14)
END=dt.date(2026,12,14)
LAST_ARCHIVE=dt.date(2026,9,30)
SHARES="WeightedAverageNumberOfSharesOutstandingBasic"

def date(s):
    return dt.date.fromisoformat(s[:10] if "-" in s else s[:4]+"-"+s[4:6]+"-"+s[6:8])

def load(prefix):
    with prefix.with_suffix(".sub").open(encoding="latin1") as f:
        filings={x["adsh"]:x for x in csv.DictReader(f,delimiter="\t",quoting=csv.QUOTE_NONE)
                 if x["form"]=="10-Q" and x["period"] and x["filed"]}
    facts=defaultdict(dict)
    with prefix.open(encoding="latin1") as f:
        for line in f:
            a,t,_,end,q,unit,seg,co,val,*_=line.split("\t")
            if a not in filings or seg or co or not val or unit!=("shares" if t==SHARES else "USD"):
                continue
            v=float(val)
            if math.isfinite(v):
                facts[a].setdefault((t,end,q),set()).add(v)
    for a,x in filings.items():
        end=date(x["period"])
        filed=max(date(x["filed"]),date(x["accepted"]) if x["accepted"] else date(x["filed"]))
        if filed<end or (filed-end).days>150:
            continue
        # Weekly close is Sunday. Only earlier filing days qualify.
        day=filed+dt.timedelta(days=(6-filed.weekday()) or 7)
        def get(tag,year=0,q="1"):
            values=set()
            for (k,d,p),vals in facts[a].items():
                if tag==k and q==p and abs((end-date(d)).days-year*365)<=(10 if year else 0):
                    values.update(vals)
            return next(iter(values)) if len(values)==1 else None
        r=dict(cik=x["cik"],sic=x["sic"],acc=a,end=end,day=day,filed=filed)
        for tag in SALES:
            sales,base=get(tag),get(tag,1)
            if sales is None or sales<0 or not base or base<0:
                continue
            r.update(tag=tag,sales=sales,base=base,growth=round((sales/base-1)*100,2),
                     op=get("OperatingIncomeLoss"),old=get("OperatingIncomeLoss",1))
            assets,debts=get("AssetsCurrent",0,"0"),get("LiabilitiesCurrent",0,"0")
            new,old=get(SHARES),get(SHARES,1)
            gross,prior=get("GrossProfit"),get("GrossProfit",1)
            r["metrics"]=dict(liquidity=assets/debts if assets is not None and debts and debts>0 else None,
                cash=next((v for q in ("3","2","1") if (v:=get("NetCashProvidedByUsedInOperatingActivities",0,q)) is not None),None),
                dilution=100*(new/old-1) if new and old and min(new,old)>0 else None,
                margin=100*(gross/sales-prior/base) if sales and gross is not None and prior is not None else None)
            break
        yield r

def replay(rows):
    history=defaultdict(list)
    sectors=defaultdict(list)
    for r in sorted(rows,key=lambda x:(x["day"],x["filed"],x["acc"])):
        if r["day"]>END:
            break
        if "growth" in r:
            history[r["cik"]].append(r)
            sectors[r["sic"],r["tag"],r["end"].toordinal()//32].append(r)
    for raw in rows:
        if not START<=raw["day"]<=END:
            continue
        if "growth" not in raw:
            yield raw,"매출 비교 불가"
            continue
        r=raw.copy()
        def eligible(x):
            return x["day"]<=r["day"] and x["filed"]<r["day"]
        peers={x["cik"]:x["growth"] for delta in (-1,0,1)
               for x in sectors[r["sic"],r["tag"],r["end"].toordinal()//32+delta]
               if r["sic"] and x["cik"]!=r["cik"] and eligible(x) and abs((x["end"]-r["end"]).days)<=31}
        r["prior"]=next((x["growth"] for x in reversed(history[r["cik"]]) if eligible(x)
                         and x["tag"]==r["tag"] and abs((r["end"]-x["end"]).days-91)<=10),None)
        status,r["reason"]=decide(r,r["metrics"],list(peers.values()))
        yield r,status

def report(rows,files):
    stats=Counter()
    issuers=set()
    yearly=defaultdict(Counter)
    examples=[]
    byfirm=defaultdict(dict)
    for r,status in replay(rows):
        stats[status]+=1
        yearly[r["day"].year][status]+=1
        issuers.add(r["cik"])
        if "sales" in r:
            byfirm[r["cik"]][r["end"]]=(r,status)
        if r["cik"] in ("1045810","1321655"):
            examples.append(dict(ticker="NVDA" if r["cik"]=="1045810" else "PLTR",day=str(r["day"]),
                            filed=str(r["filed"]),status=status,reason=r.get("reason"),acc=r["acc"]))
    # Outcomes only become visible after replay is complete.
    outcomes={}
    for years in (1,3,5):
        counts=defaultdict(Counter)
        for periods in byfirm.values():
            for end,(r,status) in periods.items():
                if (not r["sales"] or r["base"]<10_000_000 or r["prior"] is None or status=="자료 부족"
                        or end+dt.timedelta(days=365*years+90)>LAST_ARCHIVE):
                    continue
                counts[status]["eligible"]+=1
                later=[x for d,(x,_) in periods.items() if abs((d-end).days-365*years)<=10 and x["tag"]==r["tag"]]
                if len(later)!=1 or later[0]["day"]<=r["day"]:
                    continue
                counts[status]["matched"]+=1
                if later[0]["sales"]>=2*r["sales"]:
                    counts[status]["doubled"]+=1
        outcomes[years]=counts
    return dict(start=str(START),end=str(END),files=files,companies=len(issuers),counts=stats,
                yearly=yearly,outcomes=outcomes,examples=sorted(examples,key=lambda x:x["day"],reverse=True))

if __name__=="__main__":
    paths=sorted(Path(sys.argv[1]).glob("*.num"))
    rows=[r for path in paths for r in load(path)]
    print(json.dumps(report(rows,[p.stem for p in paths]),ensure_ascii=False,separators=(",",":")))
