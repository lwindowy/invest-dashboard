"""Find supporting and contrary passages in annual filings. No investment verdicts."""
import bottlenecks
import supply_evidence
import fundamentals
import hashlib
import json
import re
import sec
import time
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/751bff37182d3f1213fa05d7196b954e230abad9/"
FILES = {
    "onnx/model_quantized.onnx": "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1",
    "tokenizer.json": "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
}
THEMES = [
    "AI accelerators, high bandwidth memory, chip interconnects, timing and networking",
    "Data center electricity, cooling infrastructure and computing capacity",
    "Enterprise AI software, data integration, cybersecurity and access control",
    "Clinical trials, drug approvals, licensing, royalty revenue and reimbursement",
    "Quantum computing hardware, error correction and quantum networking",
    "Factory automation, industrial robots, control systems and machine vision",
    "Space launch services, satellite connectivity, imagery and ground systems",
    "Autonomous driving, sensors, vehicle safety and fleet operations",
    "Medical devices, diagnostic testing and clinical AI workflow",
    "Energy storage, clean power generation, batteries and grid reliability",
]
RULES = [
    (r"products?|solutions?|systems?|services?|platforms?|technolog\w+|applications?", "Our products and services meet customer needs for "),
    (r"compet\w+|advantage|differentiat\w*|proprietary|patents?|expertise|barriers|qualif\w+|switching", "Our competitive strengths, unique capabilities and barriers to entry in "),
    (r"risk|depend\w*|could|adversely|failure|may not|shortages?|delays?|unable", "Competition, substitutes or supply constraints could hurt our business in "),
]


def download(url):
    if url.startswith(("https://data.sec.gov/", "https://www.sec.gov/")):
        content = sec.get(url, timeout=14).content
    else:
        time.sleep(.25)
        req = urllib.request.Request(url, headers={"User-Agent": "personal-dashboard-bot/1.0"})
        with urllib.request.urlopen(req, timeout=14) as res:
            content = res.read(32_000_001)
    if len(content)>32_000_000:
        raise ValueError("Size limit")
    return content


class Search:
    def __init__(self, folder):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        for name, digest in FILES.items():
            path = folder/Path(name).name
            raw = path.read_bytes() if path.exists() else download(BASE+name)
            if hashlib.sha256(raw).hexdigest()!=digest:
                raise ValueError("Model checksum")
            if not path.exists():
                path.write_bytes(raw)
        self.tokenizer = Tokenizer.from_file(str(folder/"tokenizer.json"))
        self.tokenizer.enable_padding()
        self.tokenizer.enable_truncation(max_length=112)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.model = ort.InferenceSession(str(folder/"model_quantized.onnx"),options,
                                          providers=["CPUExecutionProvider"])

    def encode(self, texts):
        import numpy as np
        vectors = []
        for start in range(0,len(texts),16):
            batch = self.tokenizer.encode_batch(texts[start:start+16])
            ids = np.asarray([x.ids for x in batch],dtype=np.int64)
            mask = np.asarray([x.attention_mask for x in batch],dtype=np.int64)
            embeddings = self.model.run(None,dict(input_ids=ids,attention_mask=mask,
                                                  token_type_ids=np.zeros_like(ids)))[0]
            pooled = (embeddings*mask[:,:,None]).sum(axis=1)
            vectors.append(pooled/np.maximum(np.linalg.norm(pooled,axis=1,keepdims=True),1e-9))
        return np.concatenate(vectors)


def sentences_from(raw):
    from lxml import html
    root = html.fromstring(raw,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    for el in root.xpath("//script|//style|//table|//head"):
        el.drop_tree()
    sentences = {}
    for el in root.xpath("//p|//div[not(div) and not(p)]|//li"):
        text = " ".join(el.text_content().split())
        if not 60 <= len(text) <= 4000:
            continue
        for line in re.split(r"(?<=[.!?])\s+(?=[A-Z])",text):
            if 65<=len(line)<=390 and line.endswith(".") and len(line.split())>=12 and not re.search(
                    r"forward.looking|item 1a|table of contents|see note|10-k|accounting policies|stock-based compensation",line,re.I):
                sentences[line] = None
    return list(sentences)


def passages(sentences, index, model):
    theme = THEMES[index]
    terms = set(re.findall(r"[a-z]{4,}",theme.lower()))
    # Keep the CPU budget bounded while representing all three questions.
    groups=[]
    for pattern,_ in RULES:
        matches=[s for s in sentences if re.search(pattern,s,re.I)]
        if len(groups)==0:
            matches=[s for s in matches if not re.search(r"competit|risks?|adversely|may not|could|unable",s,re.I)]
        if len(groups)==1:
            matches=[s for s in matches if re.search(r"strength|our competitive|advantage|differentiat|proprietary|patents?|expertise|barriers|switching|compete with",s,re.I)]
        matches.sort(key=lambda s:-len(terms.intersection(re.findall(r"[a-z]+",s.lower()))))
        groups.append(matches[:42])
    lines=list(dict.fromkeys(s for group in groups for s in group))
    if not lines:
        return []
    vectors=model.encode([prefix+theme for _,prefix in RULES]+lines)
    scores=vectors[:3] @ vectors[3:].T
    used=set()
    result=[]
    for i,group in enumerate(groups):
        ranking=sorted((j for j,s in enumerate(lines) if s in group and s not in used),
                       key=lambda j:-scores[i,j])
        if ranking and scores[i,ranking[0]]>=.24:
            line=lines[ranking[0]]
            used.add(line)
            result.append(dict(kind=i,text=line))
    return result


def annual(cik, index, model, get=download):
    recent=json.loads(get("https://data.sec.gov/submissions/CIK%010d.json"%cik))["filings"]["recent"]
    i=next((i for i,f in enumerate(recent["form"]) if f in ("10-K","20-F","40-F")),None)
    if i is None:
        return {"error":"연차보고서 미확인"}
    acc=recent["accessionNumber"][i].replace("-","")
    name=recent["primaryDocument"][i]
    if not acc.isdigit() or not re.fullmatch(r"[\w.-]+\.html?",name,re.I):
        return {"error":"공시 파일 형식 확인 필요"}
    url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{name}"
    raw=get(url)
    lines=sentences_from(raw)
    return dict(url=url, operations=supply_evidence.extract(lines,raw,url), constraints=bottlenecks.mine(lines,model), checks=fundamentals.evidence(lines), form=recent["form"][i], filed=recent["filingDate"][i],
                evidence=passages(lines,index,model))


def enrich(data, universe, folder, model_factory=Search, get=download):
    state=data.get("dailyReview",{})
    if state.get("paused") or not state.get("results"):
        return
    facts={r["acc"]:r for r in universe["rows"]}
    ciks={k:r["cik"] for k,r in facts.items()}
    for row in state["results"]:
        row["scale"]=fundamentals.scale(facts.get(row["acc"]))
    state["bySector"][state["sector"]]["results"]=state["results"]
    if data.get("sourceHealth", {}).get("sec", {}).get("stopped"):
        return  # The current financial summary above needs no additional SEC request.
    pending=[r for r in state["results"] if not r.get("annual") and r["acc"] in ciks]
    pending.sort(key=lambda r:r.get("attempts",0))
    pending=[r for r in pending if r.get("attempts",0)<2]
    # Upgrade earlier rows once without rerunning the semantic model.
    upgrade=[r for r in state["results"] if r.get("annual",{}).get("url")
             and ("operations" not in r["annual"] or "checks" not in r["annual"] or "constraints" not in r["annual"]) and r.get("operationAttempts",0)<2]
    model=model_factory(folder) if pending else None
    start=time.monotonic()
    for row in (pending+upgrade)[:5]:
        if time.monotonic()-start>100 or (get is download and sec.stopped()):
            break
        if row.get("annual"):
            row["operationAttempts"]=row.get("operationAttempts",0)+1
            url=row["annual"]["url"]
            if re.fullmatch(r"https://www\.sec\.gov/Archives/edgar/data/\d+/\d+/[\w.-]+\.html?",url):
                try:
                    raw=get(url)
                    lines=sentences_from(raw)
                    row["annual"]["operations"]=supply_evidence.extract(lines,raw,url)
                    row["annual"]["checks"]=fundamentals.evidence(lines)
                    if "constraints" not in row["annual"]:
                        row["annual"]["constraints"]=bottlenecks.mine(lines,model)
                except Exception as exc:
                    print("SEC checks",row["ticker"],type(exc).__name__)
            continue
        row["attempts"]=row.get("attempts",0)+1
        try:
            row["annual"]=annual(ciks[row["acc"]],state["index"],model,get)
        except Exception as exc:
            print("SEC review",row.get("ticker",row["acc"]),type(exc).__name__)
    state["bySector"][state["sector"]]["results"]=state["results"]


def main():
    import tempfile
    folder=Path("site/data")
    path=folder/"dashboard.json"
    data=json.loads(path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as cache:
        enrich(data,json.loads((folder/"hidden.json").read_text(encoding="utf-8")),Path(cache))
    if sec.stopped():
        data.setdefault("sourceHealth",{}).setdefault("sec",{})["stopped"]=sec.stopped()
    staged=path.with_suffix(".tmp")
    staged.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False),encoding="utf-8")
    staged.replace(path)


if __name__ == "__main__":
    main()
