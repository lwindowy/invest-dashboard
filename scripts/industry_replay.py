"""Illustrative, hindsight-selected cohorts. Only contemporaneous EDGAR documents."""
import datetime as dt
import json
import re
import sys
from pathlib import Path
from filing_review import sentences_from
from bottlenecks import SEC

RULES={
 "반도체·장비":[
  ("데이터센터 수요",r"data ?center.{0,140}(?:growth|increas|strong sales|up \d+%)|(?:growth|increas|strong sales).{0,120}data ?center"),
  ("외부 생산·공급 제약",r"third.party foundries|limited number of suppliers|capacity constraints|supply constraints|depend.{0,60}foundries"),
  ("설계 채택·플랫폼",r"design wins?\b|unified.{0,35}architecture|architecture is unified|developer ecosystem|proprietary (?:software|processors|technology)"),
  ("가격·고객 위험",r"pricing pressure|price competition|customer concentration|limited number of customers")],
 "기업용 소프트웨어":[
  ("고객·구독 매출 증가",r"revenue from (?:commercial|government) customers increased|subscription.{0,60}revenues? (?:grew|increased)|increase in (?:our )?(?:cloud|subscription)"),
  ("영업·승인 지연",r"(?:long|elongated|lengthy|extended) sales cycle|sales cycle.{0,45}(?:long|unpredictable)|additional deal approval"),
  ("기존 고객 확장·유지",r"existing customers have expanded|increases in revenue from our existing customers|renewal rate (?:was|of|remained|is).{0,25}\d+%|net retention rate"),
  ("해지·집중 위험",r"limited number of customers|may not renew|termination for convenience|terminate.{0,50}for convenience")]
}

def scan(meta,lines):
    day=dt.date.fromisoformat(meta["day"])
    filed=dt.date.fromisoformat(meta["filed"])
    if not filed<day or not re.fullmatch(SEC,meta["url"]) or meta["form"] not in ("10-K","10-Q"):
        raise ValueError("invalid source or date")
    hits=[]
    for i,(label,pattern) in enumerate(RULES[meta["sector"]]):
        for line in lines:
            if i in (0,2) and re.search(r"\b(may|could|if|not|will|expect|might|unable|would)\b",line,re.I):
                continue
            if i==0 and (re.search(r"expenses?|efficiency|performance|costs?|average selling price",line,re.I)
                         or not re.search(r"revenues?|growth|demand|sales",line,re.I)):
                continue
            if i==2 and re.search(r"competitor|miss|failure|unable|loss of",line,re.I):
                continue
            if re.search(pattern,line,re.I):
                hits.append(label)
                break
    return dict(meta,hits=hits)

def build(folder):
    groups={}
    for path in sorted(folder.glob("*10-?.json")):
        meta=json.loads(path.read_text())
        lines=sentences_from(path.with_suffix("").read_bytes())
        if not lines:
            raise ValueError(path)
        row=scan(meta,lines)
        key=(row["day"],row["sector"])
        groups.setdefault(key,{}).setdefault(row["ticker"],[]).append(row)
    out=[]
    for (day,sector),companies in sorted(groups.items()):
        signals=[]
        for label,_ in RULES[sector]:
            matches=[]
            for ticker,docs in companies.items():
                hits=[d for d in docs if label in d["hits"]]
                if hits:
                    matches.append(max(hits,key=lambda d:d["filed"])["ticker"])
            signals.append(dict(label=label,tickers=matches))
        out.append(dict(day=day,sector=sector,signals=signals,
                        filings=[{k:r[k] for k in ("ticker","filed","url","form","hits")} for docs in companies.values() for r in docs]))
    return out

if __name__=="__main__":
    print(json.dumps(build(Path(sys.argv[1])),ensure_ascii=False,separators=(",",":")))
