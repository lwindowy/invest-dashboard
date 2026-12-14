"""Join prices only after screening. This illustrative list cannot drive selection."""
import datetime as dt
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

def series(path,cut):
    d=json.loads(path.read_text())["chart"]["result"][0]
    zone=ZoneInfo(d["meta"]["exchangeTimezoneName"])
    return {day:p for t,p in zip(d["timestamp"],d["indicators"]["adjclose"][0]["adjclose"])
            if (day:=dt.datetime.fromtimestamp(t,zone).date())<cut and p and p>0}

def forward(stock,index,day,years):
    dates=stock.keys() & index.keys() if index else stock.keys()
    def after(start):
        return min((d for d in dates if 0<=(d-start).days<=7),default=None)
    entry=after(day+dt.timedelta(days=1))
    if not entry:
        return None
    target=entry.replace(year=entry.year+years,day=28 if entry.month==2 and entry.day==29 else entry.day)
    end=after(target)
    if end:
        ratio=stock[end]/stock[entry]
        return dict(entry=str(entry),exit=str(end),multiple=round(ratio,3),
                    excess=round(100*(ratio-index[end]/index[entry]),1) if index else None)

def join(report,path):
    prices={k:series(path/k,dt.date.fromisoformat(report["end"])) for k in
            ("SPY","NVDA","PLTR","^KS11","005930.KS","000660.KS","BTC-USD")}
    for row in report["examples"]:
        row["returns"]=[forward(prices[row["ticker"]],prices["SPY"],dt.date.fromisoformat(row["day"]),y)
                        for y in (1,3,5)]
    report["priceOnly"]=[dict(ticker=k,day=str(day),returns=[
        forward(prices[k],prices["^KS11"] if k.endswith(".KS") else None,day,y) for y in (1,3,5)])
        for year in range(2017,2026) for day in [dt.date(year,1,1)]
        for k in ("005930.KS","000660.KS","BTC-USD")]
    return report

if __name__=="__main__":
    print(json.dumps(join(json.loads(Path(sys.argv[1]).read_text()),Path(sys.argv[2])),ensure_ascii=False,separators=(",",":")))
