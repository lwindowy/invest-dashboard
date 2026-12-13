"""Daily discussion samples. Keep counts and public HN item IDs only."""
import datetime as dt
import html
import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

APE = "https://apewisdom.io/api/v1.0/filter/all-stocks/page/"
HN = "https://hn.algolia.com/api/v1/search_by_date?"
ALIASES = dict(KLAC="KLA Corp", NVDA="Nvidia", AMD="AMD", INTC="Intel", MSFT="Microsoft", GOOGL="Google",
               AAPL="Apple", AMZN="Amazon", TSLA="Tesla", PLTR="Palantir", AVGO="Broadcom",
               ANET="Arista Networks", COHR="Coherent Corp", MCHP="Microchip Technology",
               DIOD="Diodes Inc", CRDO="Credo Technology", SITM="SiTime", MRVL="Marvell",
               LSCC="Lattice Semiconductor", FORM="FormFactor", MU="Micron Technology",
               LLY="Eli Lilly", SNOW="Snowflake Inc", NET="Cloudflare", NOW="ServiceNow")


def search_name(t, name):
    name = re.sub(r"\s+/[A-Z]+/?$","",name or "")
    name = re.sub(r"[, .]+(?:inc|corp|corporation|plc|ltd|limited|holdings?|co)\.?$","",name,flags=re.I)
    return ALIASES.get(t,name.strip() if len(name.strip())>=5 else "")


def query(name,now):
    return HN+urlencode(dict(query=name,typoTolerance="false",numericFilters=f"created_at_i<{now},created_at_i>{now-1209600}",tags="comment",hitsPerPage=60,
                             attributesToRetrieve="objectID,created_at_i,comment_text",attributesToHighlight="none"),safe=",")


def fetch(url):
    req = Request(url,headers={"User-Agent":"invest-dashboard community review/1.0"})
    with urlopen(req,timeout=12) as r:
        return json.loads(r.read(2_000_000))


TOPICS = {
    "성능":r"speed|faster|slow|performance|benchmark|latency",
    "가격":r"price|cost|cheap|expensive|pricing",
    "도입":r"adopt|deploy|migration|switching|production|customer",
    "안정성":r"bugs?|crash|outage|security|failure|reliab\w*",
    "공급":r"supply|shortage|availability|capacity|shipping",
}
GOOD = r"excellent|impressive|better|faster|reliable|cheaper|efficient|love|great|superior"
BAD = r"worse|slower|unreliable|overpriced|expensive|broken|terrible|poor|disappointing|inferior"


def sample(payload,name,now):
    hits = payload["hits"]
    seen = set()
    periods = [dict(n=0,good=0,bad=0) for _ in range(2)]
    topics, links = {}, {}
    mention = re.compile(r"(?<!\w)"+re.escape(name)+r"(?!\w)",re.I)
    for hit in hits:
        age = now-int(hit["created_at_i"])
        key = str(hit["objectID"])
        if not key.isdigit() or not 0<=age<14*86400:
            continue
        text = html.unescape(re.sub(r"<[^>]+>"," ",(hit.get("comment_text") or "").replace("<p>",". ")))
        lines = [s for s in re.split(r"[.!?;\n]",text) if mention.search(s)]
        text = " ".join(" ".join(lines).lower().split())
        if not text or text in seen:
            continue
        seen.add(text)
        week = int(age//604800)
        bucket = periods[week]
        bucket["n"] += 1
        tone = re.sub(r"\b(?:not|never|isn't|aren't|wasn't|don't|doesn't)\b(?:\s+\w+){1,3}","",text)
        good,bad = (bool(re.search(r"\b(?:"+expr+r")\b",tone)) for expr in (GOOD,BAD))
        label = "good" if good and not bad else "bad" if bad and not good else None
        if label:
            bucket[label] += 1
        if not week:
            if label:
                links.setdefault(label,key)
            for topic,expr in TOPICS.items():
                if re.search(r"\b(?:"+expr+r")\b",text):
                    topics[topic] = topics.get(topic,0)+1
                    links.setdefault(topic,key)
    limited = bool(hits and payload.get("nbHits",len(hits))>len(hits)
                   and min(h["created_at_i"] for h in hits)>now-14*86400)
    return dict(weeks=periods,limited=limited,topics=topics,links=links,name=name,at=now)


def reddit(get,now):
    first = get(APE+"1")
    total = int(first["pages"])
    if total<1 or not first["results"]:
        raise ValueError("No ranking")
    stocks = {}
    for i in range(1,min(10,total)+1):
        data = first if i==1 else get(APE+str(i))
        if int(data["current_page"])!=i or not data["results"]:
            raise ValueError("Missing ranking page")
        for item in data["results"]:
            last = item.get("mentions_24h_ago")
            stocks.setdefault(item["ticker"],dict(n=int(item["mentions"]),rank=int(item["rank"]),
                                                prev=int(last) if str(last).isdigit() else None,at=now))
    return stocks


def update(data,universe,get=fetch,now=None):
    state = data.get("dailyReview",{})
    rows = state.get("results",[])
    if state.get("paused") or not rows:
        return
    now = int(time.time() if now is None else now)
    names = {r["t"]:r["name"] for r in universe["rows"]}
    if any("reddit" not in r and r.get("redditTries",0)<2 for r in rows):
        try:
            stocks = reddit(get,now)
        except Exception as exc:
            print("ApeWisdom",type(exc).__name__)
            stocks = None
        for row in rows:
            row["redditTries"] = row.get("redditTries",0)+1
            if stocks is not None:
                row["reddit"] = stocks.get(row["ticker"],dict(at=now))
    pending = [r for r in rows if "hn" not in r and r.get("hnTries",0)<2]
    for row in sorted(pending,key=lambda r:r.get("hnTries",0))[:5]:
        row["hnTries"] = row.get("hnTries",0)+1
        t = row["ticker"]
        name = search_name(t,names.get(t))
        if not name:
            row["hn"] = {"skip":True}
            continue
        try:
            row["hn"] = sample(get(query(name,now)),name,now)
        except Exception as exc:
            print("HN",t,type(exc).__name__)
    state["bySector"][state["sector"]]["results"] = rows


if __name__ == "__main__":
    folder = Path("site/data")
    path = folder/"dashboard.json"
    data = json.loads(path.read_text())
    update(data,json.loads((folder/"hidden.json").read_text()))
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False))
    tmp.replace(path)
