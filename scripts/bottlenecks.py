"""Mine constraint objects before ranking. No ticker or sector allowlist for discovery."""
import datetime as dt
import json
import os
import re
from pathlib import Path

# Translations are display helpers, never an inclusion condition.
GLOSS={"indium phosphide":"인화인듐","memory":"메모리","space":"설치 공간","power":"전력","cooling":"냉각","bandwidth":"대역폭","water":"용수","labor":"인력","electricity":"전력","transformer":"변압기","wafer":"웨이퍼","packaging":"패키징","substrate":"기판"}
CUE = r"(?:shortages?|bottlenecks?|constraints?|delays?|disruptions?|lead times?|capacity limitations?)"
HEDGE = r"may|might|would|could|can|if|should|potential\w*|risks?|expect\w*|possible|anticipat\w*|aims?|designed|targets?|helps?|overcome|solve\w*|historically|previously|past|formerly|covid|at times|from time to time|last year|in recent years|had|previous|aim|mitigate|shorter|typical|budgetary|variable consideration|reduce|offer|offers|designed|addressing|planning|believe|plan|general improvements"
RELIEF = r"eased|resolved|improved|alleviated|normalized|shortened|subsided|ended|abated|no longer|eliminated"
ACTIVE = r"is|are|has|have|currently|remain\w*|continue\w*|ongoing|now|face|faces|experiencing|require\w*|increasingly|still"
STOP = set("""a an the it its and to for on of with in at from as we our us their his by or have has do due caused given where when these those such risks that is are been being be than there this currently continue resulted persistent ongoing continued significant certain also all new other limited increasing lack current potential resulting long extended longer short high higher rising stringent some various industry-wide global worldwide general overall including related additional both among constraints shortages disruptions supply chain capacity inventory resource resources customer customers product products service services material materials component components technology market business financial demand production manufacturing time lead industry operating order orders delays expected experiencing face faces experienced control systems system possible any such increased critical major severe acute existing future certain through into between under around which during more particular key very more many cost costs quality delivery within placing assets supplier suppliers varying requires require often release development near term outpaced""".split())
SEC = r"https://www\.sec\.gov/Archives/edgar/data/(\d+)/\d+/[\w.-]+\.html?"

def mentions(line):
    line=line.lower().replace("‑","-").replace("–","-")
    for m in re.finditer(r"\b"+CUE+r"\b",line):
        left=re.search(r"((?:[a-z][a-z0-9-]*\s+){1,4})$",line[:m.start()])
        right=re.match(r"\s+(?:of|in|for|with|on)\s+((?:[a-z][a-z0-9-]*\b\s*){1,4})",line[m.end():])
        if m.group().startswith("constraint") and right and "of " in right[0]:
            right=None
        for side,reverse in ((left,True),(right,False)):
            if not side:
                continue
            words=side[1].split()
            if reverse:
                words.reverse()
            topic=[]
            for word in words:
                if word in STOP or len(word)<2:
                    if topic or word not in {"our","their","the","a","an","certain","significant","long","extended","supply","production","capacity","manufacturing","critical","persistent","ongoing"}:
                        break
                    continue
                topic.append(word)
                if len(topic)==3:
                    break
            if topic:
                yield ' '.join(reversed(topic) if reverse else topic)
        # A specific input being expanded in response to a constraint.
        for x in re.findall(r"\bexpanding (?:our )?([a-z-]+(?: [a-z-]+)?) capacity",line):
            if not set(x.split()) & STOP:
                yield x

def mine(lines,model=None):
    rows=[]
    for line in lines:
        if re.search(r"\b(no longer (?:limited|subject)|depreciation|internal controls?)\b",line,re.I):
            continue
        if not re.search(r"\b"+CUE+r"\b",line,re.I) or re.search(r"\b(?:"+HEDGE+r")\b",line,re.I):
            continue
        if re.search(r"\b(?:not|never|without|none|no(?! longer)|neither|cannot|unlikely|unaffected)\b|n['’]t\b",line,re.I):
            continue
        relief=bool(re.search(r"\b(?:"+RELIEF+r")\b",line,re.I))
        if not relief and not re.search(r"\b(?:"+ACTIVE+r")\b",line,re.I):
            continue
        for term in dict.fromkeys(mentions(line)):
            rows.append(dict(term=term,text=line,relief=relief))
    rows=rows[:60]
    if model and rows:
        try:
            vectors=model.encode(["Our operations are currently limited by shortages or long delivery times.",
                                  "We advertise solutions or describe a hypothetical future risk."]+[r["text"] for r in rows])
            for row,v in zip(rows,vectors[2:]):
                row["semantic"]=round(float(v @ (vectors[0]-vectors[1])),3)
        except Exception as exc:
            print("Constraint ranking",type(exc).__name__)
    return sorted(rows,key=lambda x:-x.get("semantic",0))[:12]

def recent(value,day,age):
    try:
        return 0<=(day-dt.date.fromisoformat(value)).days<=age
    except (ValueError,TypeError):
        return False

def context(group,snapshot,term,day):
    links=[]
    feeds=[("채용",snapshot.get("hiring") or {})]
    feeds+=[(k,v) for k,v in group.get("funding",{}).items() if k in ("calls","contract","grant")]
    feeds+=[(v.get("label",k),v) for k,v in group.get("sources",{}).items() if k!="hn"]
    for label,feed in feeds:
        if feed.get("error") or not recent(feed.get("date"),day,30):
            continue
        for item in feed.get("items",[]):
            text=item.get("title") or item.get("description") or ""
            if item.get("date") and not recent(item["date"],day,180):
                continue
            if re.search(r"\b"+re.escape(term)+r"\b",text,re.I) and item.get("url"):
                links.append(dict(label={"calls":"지원 공고","contract":"계약","grant":"보조금"}.get(label,label),
                                  text=text,url=item["url"],date=feed["date"]))
                break
    return links[:3]

def registered(group,term):
    known=group.get("radar",{}).get("terms")
    return (GLOSS.get(term,term) in (group.get("now","")+" "+group.get("next",""))
            or (known and re.search(r"\b(?:"+known+r")\b",term,re.I)))

def analyze(group,snapshot,day,prior):
    buckets={}
    scanned=0
    for row in snapshot.get("results",[]):
        counted=False
        for kind in ("annual","earnings"):
            doc=row.get(kind) or {}
            date=doc.get("filed") or doc.get("date")
            url=doc.get("release") or doc.get("url") or ""
            match=re.fullmatch(SEC,url)
            if not match or not recent(date,day,400 if kind=="annual" else 150):
                continue
            if "constraints" in doc:
                counted=True
            for hit in doc.get("constraints",[]):
                term=hit["term"]
                if registered(group,term):
                    continue
                years=re.findall(r"\b20\d\d\b",hit["text"])
                if any(int(y)!=int(date[:4]) for y in years):
                    continue
                buckets.setdefault(term,[]).append(dict(hit,date=date,url=url,ticker=row["ticker"],issuer=match[1],
                                                    observed=snapshot.get("date") or str(day),age=400 if kind=="annual" else 150))
        scanned+=counted
    # Reuse dated excerpts across rotating batches without recounting the same filing.
    for row in prior.get("archive",[]):
        term=row["term"]
        if (recent(row["observed"],day,30) and recent(row["date"],day,row["age"])
                and not registered(group,term) and re.fullmatch(SEC,row["url"])):
            buckets.setdefault(term,[]).append(row)
    archive={}
    for term,rows in buckets.items():
        for r in rows:
            archive.setdefault((r["url"],r["text"],term),r)
    seen={t:v for t,v in prior.get("seen",{}).items() if recent(v,day,365)}
    cards=[]
    for term,rows in buckets.items():
        positive={}
        contrary=[]
        texts=set()
        for row in sorted(rows,key=lambda r:r["date"],reverse=True):
            key=re.sub(r"\W","",row["text"].casefold())
            if key in texts:
                continue
            texts.add(key)
            if row["relief"]:
                contrary.append(row)
            else:
                positive.setdefault(row["issuer"],row)
        if not positive:
            continue
        links=context(group,snapshot,term,day)
        status="완화 근거 있음" if contrary else "복수 기업 언급" if len(positive)>1 else "단일 기업 단서"
        seen.setdefault(term,str(day))
        label=GLOSS.get(term,term)
        expansion=any(re.search(r"\b(expanding|investing|expansion)\b",r["text"],re.I) for r in positive.values())
        question=(f"{label} 증설이 수요를 따라가지 못해 고객 납기가 길어질까?" if expansion else
                  f"{label} 제약 때문에 {group.get('radar',{}).get('buyer') or '구매 기업'}의 도입 일정이 늦어질까?")
        check=("증설 가동일과 고객 주문 잔량을 비교하세요. 가동 후 잔량과 납기가 함께 줄면 가설이 약해집니다." if expansion else
               "다른 고객의 납품 일정과 대체 공급처를 확인하세요. 공급처를 바꿔도 일정과 비용이 유지되면 가설이 약해집니다.")
        cards.append(dict(term=term,label=label,question=question,check=check,first=seen[term],status=status,count=len(positive),
                          evidence=list(positive.values())[:3],counter=contrary[:2],links=links))
    for card in cards:
        old=next((x for x in prior.get("items",[]) if x["term"]==card["term"]),None)
        if old and old.get("status")!=card["status"]:
            card["change"]=dict(day=str(day),before=old["status"])
        elif old and old.get("change"):
            card["change"]=old["change"]
    cards.sort(key=lambda c:(bool(c["counter"]),-c["count"],-len(c["links"]),
                             -max(r.get("semantic",0) for r in c["evidence"]),c["term"]))
    return dict(date=str(day),scanned=scanned,total=len(snapshot.get("results",[])),seen=seen,items=cards[:3],
                archive=sorted(archive.values(),key=lambda r:r["observed"],reverse=True)[:80])

def update(data,previous,day):
    old={s["name"]:s.get("discovery",{}) for s in previous.get("sectors",[])}
    state=data.get("dailyReview",{})
    for group in data.get("sectors",[]):
        name=group["name"]
        snapshot=state.get("bySector",{}).get(name,{})
        group["discovery"]=analyze(group,snapshot,day,old.get(name,{}))

if __name__=="__main__":
    path=Path("site/data/dashboard.json")
    prev=Path(os.environ["RUNNER_TEMP"])/"prev.json"
    data=json.loads(path.read_text())
    update(data,json.loads(prev.read_text()) if prev.exists() else {},dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date())
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")))
    tmp.replace(path)
