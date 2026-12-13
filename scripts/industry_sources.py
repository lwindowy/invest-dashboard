"""Refresh one sector per run. Store only dated source metadata."""
import datetime as dt
import html
import json
import os
import re
from pathlib import Path
from urllib.parse import urlencode, quote
from urllib.request import urlopen, Request

# Search words and stricter local relevance checks, in sectors.json order.
TOPICS = [
    ("semiconductor",r"semiconductors?|chipsets?|chip manufacturing|microchips?|accelerators?|GPUs?|HBM|interconnects?"),
    ("data center",r"data cent(?:er|re)s?|rack cooling"),
    ("AI agent",r"AI agents?|agentic AI|AI security|autonomous agents?"),
    ("drug discovery",r"drug discovery|drug development|biopharmaceuticals?|clinical trials?"),
    ("quantum computing",r"quantum (?:comput\w+|network\w*|communication\w*)|qubits?"),
    ("robotics",r"robots?|robotic\w*|industrial automation"),
    ("satellite",r"satellites?|orbital launch|spacecraft"),
    ("autonomous vehicles",r"autonomous (?:cars?|driving|vehicles?)|self.driving|robotaxis?"),
    ("medical devices",r"medical devices?|medical imaging|diagnostic devices?"),
    ("energy storage",r"energy storage|battery storage|grid storage"),
]
LABELS={"us":"미국 연방관보","uk":"영국 정부","paper":"Crossref 연구","hn":"Hacker News"}
HOSTS={"us":"www.federalregister.gov","uk":"www.gov.uk","paper":"doi.org","hn":"news.ycombinator.com"}
KST=dt.timezone(dt.timedelta(hours=9))


def urls(index,day):
    q=TOPICS[index][0]
    start=day-dt.timedelta(days=60)
    stamp=lambda d:int(dt.datetime.combine(d,dt.time(),KST).timestamp())
    return {
        "us":"https://www.federalregister.gov/api/v1/documents.json?"+urlencode({"conditions[term]":q,"order":"newest","per_page":60}),
        "uk":"https://www.gov.uk/api/search.json?"+urlencode(dict(q=q,order="-public_timestamp",count=60,fields="title,link,public_timestamp,description")),
        "paper":"https://api.crossref.org/works?"+urlencode({"query.title":q,"sort":"published","order":"desc","rows":30,"select":"title,DOI,published","filter":f"from-pub-date:{start},until-pub-date:{day},type:journal-article"}),
        "hn":"https://hn.algolia.com/api/v1/search_by_date?"+urlencode(dict(query=q,tags="story",typoTolerance="false",restrictSearchableAttributes="title",hitsPerPage=250,attributesToRetrieve="title,objectID,created_at_i",attributesToHighlight="none",numericFilters=f"created_at_i>={stamp(start)},created_at_i<{stamp(day)}")),
    }


def fetch(url):
    with urlopen(Request(url,headers={"User-Agent":"invest-dashboard/1.0 (+https://lwindowy.github.io/invest-dashboard/)"}),timeout=15) as r:
        return json.loads(r.read(3000000))


def fields(k,row):
    if k=="hn":
        key=str(row["objectID"])
        if not key.isdigit():
            raise ValueError
        return dt.datetime.fromtimestamp(row["created_at_i"],KST).date(),row["title"],"",f"https://news.ycombinator.com/item?id={key}"
    if k=="paper":
        date=dt.date(*row["published"]["date-parts"][0])
        doi=row["DOI"]
        if not doi.startswith("10."):
            raise ValueError
        return date,row["title"][0],"","https://doi.org/"+quote(doi,safe="/")
    if k=="uk":
        return dt.date.fromisoformat(row["public_timestamp"][:10]),row["title"],row.get("description"),"https://www.gov.uk"+row["link"]
    return dt.date.fromisoformat(row["publication_date"]),row["title"],row.get("abstract"),row["html_url"]


def shifts(items,day):
    # Count distinct headlines carrying each two-word phrase, not raw occurrences.
    skip=set("a an and are as at be by for from has have how in is it its new of on or that the this to was what why will with".split())
    counts={}
    sizes=[0,0]
    for item in items:
        age=(day-dt.date.fromisoformat(item["date"])).days
        if not 1<=age<=60:
            continue
        i=int(age>30)
        sizes[i]+=1
        words=re.findall(r"[a-z][a-z0-9-]+",item["title"].lower())
        for term in {a+" "+b for a,b in zip(words,words[1:]) if a not in skip and b not in skip}:
            counts.setdefault(term,[[],[]])[i].append(item["url"])
    changes=[]
    if min(sizes)>=5:
        for term,(new,old) in counts.items():
            if len(new)>=3 and len(new)>=2*len(old) and len(new)/sizes[0]>=2*len(old)/sizes[1]:
                changes.append(dict(term=term,recent=len(new),prior=len(old),examples=new[:3]))
    return dict(sizes=sizes,changes=sorted(changes,key=lambda x:(-x["recent"],x["term"]))[:3])


def parse(k,payload,index,day):
    rows=payload["message"]["items"] if k=="paper" else payload["hits" if k=="hn" else "results"]
    if not isinstance(rows,list):
        raise ValueError("invalid source")
    dates=[]
    seen=set()
    items=[]
    pattern=re.compile(r"\b(?:"+TOPICS[index][1]+r")\b",re.I)
    for row in rows:
        try:
            date,title,body,url=fields(k,row)
            dates.append(date)
            if not 0<=(day-date).days<=60 or not url.startswith("https://"+HOSTS[k]+"/"):
                continue
            title=" ".join(html.unescape(re.sub(r"<[^>]+>"," ",title)).split())
            if not pattern.search(title+" "+(body or "")):
                continue
            if index==0 and re.search(r"critical material list|critical minerals",title,re.I):
                continue
            if index==0 and re.search(r"photocatal|photovoltaic|water splitting|nanomaterials|wastewater",title,re.I):
                continue
            if index==0 and k=="paper" and not re.search(r"memory|transistor|chip|optical|integrated circuit|wafer|interconnect|packaging|fabrication|logic|processor|DRAM|manufacturing|bandwidth|lithography",title,re.I):
                continue
            key=re.sub(r"\W","",title.lower())
            if not key or key in seen or url in seen:
                continue
            seen.update((key,url))
            items.append(dict(date=str(date),title=title[:230],url=url))
        except (TypeError,KeyError,IndexError,ValueError,OverflowError,AttributeError):
            continue
    items.sort(key=lambda x:x["date"],reverse=True)
    result=dict(label=LABELS[k],date=str(day),items=items[:4],count=len(items))
    covered=k=="hn" and payload.get("exhaustiveNbHits") and payload.get("nbHits")==len(rows)
    if k in ("us","uk") and dates and len(dates)==len(rows):
        covered=min(dates)<day-dt.timedelta(days=60) or payload.get("count" if k=="us" else "total")==len(rows)
    if covered:
        result["trend"]=shifts(items,day)
    return result


def update(data,previous,day,get=fetch):
    sectors=data.get("sectors",[])
    if len(sectors)!=len(TOPICS):
        return
    prior={s["name"]:s.get("sources",{}) for s in previous.get("sectors",[])}
    for s in sectors:
        s["sources"]=prior.get(s["name"],{}).copy()
    active=data.get("dailyReview",{}).get("index",0)
    def needed(s):
        return [k for k in LABELS if s["sources"].get(k,{}).get("attempt")!=str(day)]
    order=[(active+i)%len(sectors) for i in range(len(sectors))]
    index=next((i for i in order if needed(sectors[i])),None)
    if index is None:
        return
    group=sectors[index]["sources"]
    for k,url in urls(index,day).items():
        try:
            info=parse(k,get(url),index,day)
        except Exception as exc:
            print("industry source",index,k,type(exc).__name__)
            info=dict(group.get(k,{}),label=LABELS[k],error=True)
        group[k]=dict(info,attempt=str(day))


if __name__=="__main__":
    path=Path("site/data/dashboard.json")
    prev=Path(os.environ["RUNNER_TEMP"])/"prev.json"
    data=json.loads(path.read_text())
    update(data,json.loads(prev.read_text()) if prev.exists() else {},dt.datetime.now(KST).date())
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False))
    tmp.replace(path)
