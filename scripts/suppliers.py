"""Trace supply evidence across sectors. No change to watchlists or alerts."""
import datetime as dt
import json
import os
import re
from pathlib import Path
from lxml import html
from bottlenecks import recent, SEC
import sec
from filing_review import sentences_from, download
from supply_evidence import extract

CONFIG=json.loads(Path(__file__).with_name("supply_sources.json").read_text())
BROAD={"space","cost","price","budget","staff","time","labor","resources","funding","talent","capital"}

def legal(value):
    return " ".join(re.findall(r"[^\W_]+",value.casefold()))

def subsidiaries(raw):
    doc=html.fromstring(raw,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    return sorted({legal(c.text_content()) for c in doc.xpath("//tr/td[1]")
                   if 4<=len(c.text_content().strip())<=140 and legal(c.text_content())})

def matches(term,text):
    if re.search(r"\b"+re.escape(term)+r"\b",text,re.I):
        return True
    return any(re.search(r"\b"+re.escape(alias)+r"\b",text) for alias in CONFIG["aliases"].get(term,[]))

def collect(data,previous,day,names,get):
    docs={}
    active=set()
    for group in data["sectors"]:
        active.update(x["term"] for x in group.get("discovery",{}).get("items",[]))
    prior=previous.get("supplyCache",{})
    for key,d in prior.get("reports",{}).items():
        if recent(d.get("observed"),day,30) and recent(d.get("filed"),day,400) and re.fullmatch(SEC,d["url"]):
            docs[key]=d
    for snapshot in data.get("dailyReview",{}).get("bySector",{}).values():
        if not recent(snapshot.get("date") or str(day),day,30):
            continue
        for row in snapshot.get("results",[]):
            d=row.get("annual",{})
            match=re.fullmatch(SEC,d.get("url",""))
            if not match or "operations" not in d or not recent(d.get("filed"),day,400):
                continue
            key=match[1]
            if docs.get(key,{}).get("filed","")>d["filed"]:
                continue
            docs[key]=dict(ticker=row["ticker"],name=names.get(key,""),url=d["url"],filed=d["filed"],
                           observed=snapshot.get("date") or str(day),operations=d["operations"])
    failed=[]
    for ref in CONFIG["comparison"]:
        if ref["term"] not in active or not recent(ref["filed"],day,400):
            continue
        key=re.fullmatch(SEC,ref["url"])[1]
        if key in docs:
            continue
        if data.get("sourceHealth",{}).get("sec",{}).get("stopped") or (get is download and sec.stopped()):
            failed.append(ref["ticker"])
            continue
        try:
            raw=get(ref["url"])
            lines=sentences_from(raw)
            if not lines:
                raise ValueError("empty report")
            docs[key]=dict(ref,observed=str(day),operations=extract(lines,raw,ref["url"]))
        except Exception as exc:
            print("Comparison",ref["ticker"],type(exc).__name__)
            failed.append(ref["ticker"])
    data["supplyCache"]=dict(reports=docs,exhibits={})
    return docs,failed

def sources(group,term,day):
    patents=[p for p in CONFIG["patents"] if p["term"]==term and p["date"]<=str(day)]
    awards=[]
    for kind in ("contract","grant"):
        feed=group.get("funding",{}).get(kind,{})
        if feed.get("error") or not recent(feed.get("date"),day,30):
            continue
        for award in feed.get("items",[]):
            if (not award.get("start") or award["start"]<=str(day)) and matches(term,award.get("description","")) and award.get("recipient") not in (None,"수령처 미확인",""):
                awards.append(dict(award,kind=kind))
    return patents,awards

def evidence(doc,term):
    ops=doc["operations"]
    found={}
    for key in ("production","expansion","orders","risk"):
        found[key]=next((x for x in ops.get(key,[]) if matches(term,x)),None)
    if found["production"]:
        found["production"]=next((x for x in ops.get("production",[]) if matches(term,x) and
                                  re.search(r"\bwe (?:currently )?(?:supply|sell|manufacture|produce)\b",x,re.I)),found["production"])
    if found["production"] and re.search(r"\b(?:we buy|we purchase|we source|we use|purchased|procured|sourced|rely on|require|requires|using)\b",found["production"],re.I):
        found["production"]=None
    if not (found["production"] or found["expansion"]):
        return None
    if not found["orders"]:
        found["otherOrder"]=next(iter(ops.get("orders",[])),None)
    # Business roles are clues, not verified buyer/seller relationships.
    text=found["production"] or found["expansion"]
    role="공급·생산" if found["production"] else "증설"
    if term=="indium phosphide":
        if re.search(r"substrates?",text,re.I):
            role="기판 공급"
        elif re.search(r"lasers?|photodiodes?",text,re.I):
            role="레이저·광소자 생산"
    return dict(found,role=role,ticker=doc["ticker"],url=doc["url"],filed=doc["filed"])

def update(data,previous,day,names,get=download):
    docs,failed=collect(data,previous,day,names,get)
    old=previous.get("supplyCache",{}).get("exhibits",{})
    cache=data["supplyCache"]["exhibits"]
    budget=3
    for group in data["sectors"]:
        for card in group.get("discovery",{}).get("items",[]):
            term=card["term"]
            result=card["supply"]=dict(scanned=len(docs),failed=[x["ticker"] for x in CONFIG["comparison"] if x["term"]==term and x["ticker"] in failed],items=[],broad=term in BROAD)
            if result["broad"]:
                result["scanned"]=0
                continue
            patents,awards=sources(group,term,day)
            pool=[]
            for cik,doc in docs.items():
                supplier=evidence(doc,term)
                if supplier:
                    pool.append((cik,doc,supplier))
            pool.sort(key=lambda x:(not x[2]["orders"],not x[2]["production"],not x[2]["expansion"],x[2]["ticker"]))
            result["total"]=len(pool)
            result["comparison"]=[x["ticker"] for x in CONFIG["comparison"] if x["term"]==term and re.fullmatch(SEC,x["url"])[1] in docs]
            for cik,doc,supplier in pool[:3]:
                ex=doc["operations"].get("exhibit","")
                entities={}
                if doc.get("name"):
                    entities[legal(doc["name"])]=None
                if (patents or awards) and re.fullmatch(SEC,ex) and ex.rsplit("/",1)[0]==doc["url"].rsplit("/",1)[0]:
                    if ex in old:
                        cache[ex]=old[ex]
                    if (ex not in cache and budget and not data.get("sourceHealth",{}).get("sec",{}).get("stopped")
                            and not (get is download and sec.stopped())):
                        budget-=1
                        try:
                            records=subsidiaries(get(ex))
                            if records:
                                cache[ex]=records
                        except Exception as exc:
                            print("Exhibit 21",doc["ticker"],type(exc).__name__)
                    if ex not in cache:
                        supplier["unavailable"]=True
                    for name in cache.get(ex,[]):
                        entities.setdefault(name,ex)
                supplier["patents"]=[dict(p,via=entities[legal(p["assignee"])]) for p in patents
                                     if legal(p["assignee"]) in entities]
                supplier["awards"]=[dict(a,via=entities[legal(a["recipient"])]) for a in awards
                                    if legal(a["recipient"]) in entities][:3]
                result["items"].append(supplier)

if __name__=="__main__":
    path=Path("site/data/dashboard.json")
    prev=Path(os.environ["RUNNER_TEMP"])/"prev.json"
    names={str(r["cik"]):r["name"] for r in json.loads(path.with_name("hidden.json").read_text())["rows"]}
    data=json.loads(path.read_text())
    update(data,json.loads(prev.read_text()) if prev.exists() else {},dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date(),names)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")))
    tmp.replace(path)
