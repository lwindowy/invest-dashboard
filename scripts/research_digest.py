"""Public-only input for the daily analyst and a validated seven-day digest."""
import datetime as dt
import json
import os
import re
from pathlib import Path


def valid(note, day, sectors):
    def clean(x, size=500):
        return isinstance(x,str) and 0<len(x.strip())<=size and not re.search(r"[<>]|https?://",x,re.I)
    if not isinstance(note,dict) or note.get("date")!=day or note.get("sector") not in sectors:
        return False
    if set(note)!={"date","sector","title","thesis","counter","next","cases"}:
        return False
    if not all(clean(note[k]) for k in ("title","thesis","counter","next")):
        return False
    cases=note["cases"]
    if not isinstance(cases,list) or len(cases)>3:
        return False
    for c in cases:
        if not isinstance(c,dict) or set(c)!={"ticker","url","fact","question"}:
            return False
        if not all(clean(c[k]) for k in ("fact","question")):
            return False
        if not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,9}",str(c["ticker"])) or not isinstance(c["ticker"],str):
            return False
        if not isinstance(c["url"],str) or not re.fullmatch(r"https://www\.sec\.gov/Archives/edgar/data/\d+/\d+/[\w.-]+\.html?",c["url"]):
            return False
    return True


def run(folder, temp, today):
    path=folder/"dashboard.json"
    data=json.loads(path.read_text())
    state=data.get("dailyReview",{})
    sectors={s["name"]:s for s in data.get("sectors",[])}
    packet=dict(generated_at=data["generated_at"],date=state.get("date"),paused=state.get("paused"),
                sector=state.get("sector"),results=state.get("results",[]))
    group=sectors.get(state.get("sector"),{})
    packet["context"]={k:group.get(k) for k in ("demand","now","next","risk","radar","sources","chain","funding","discovery")}
    if group.get("discovery"):
        packet["context"]["discovery"]={k:v for k,v in group["discovery"].items() if k not in ("seen","archive")}
    packet["korea"]=state.get("bySector",{}).get(state.get("sector"),{}).get("korea")
    packet["hiring"]=state.get("bySector",{}).get(state.get("sector"),{}).get("hiring")
    if (group.get("radar") or {}).get("capex"):
        packet["investment"]=data.get("investment")
        packet["capex"]=data.get("capex")
    (folder/"research_queue.json").write_text(json.dumps(packet,ensure_ascii=False,allow_nan=False))
    notes=[]
    for i in range(7):
        day=(today-dt.timedelta(days=i)).isoformat()
        f=temp/"sector-notes"/(day+".json")
        try:
            if not f.is_file() or f.stat().st_size>24000:
                continue
            note=json.loads(f.read_text())
            if valid(note,day,sectors):
                notes.append(note)
        except (ValueError,OSError,RecursionError):
            continue
    data["sectorNotes"]=notes
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")))
    tmp.replace(path)


if __name__=="__main__":
    run(Path("site/data"),Path(os.environ["RUNNER_TEMP"]),dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date())
