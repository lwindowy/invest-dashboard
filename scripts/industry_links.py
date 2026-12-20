"""Conditional sector links. Publication and hiring signals are not orders."""
import datetime as dt
import json
import re
import time
import sec
from pathlib import Path
from bottlenecks import mine
from filing_review import download, sentences_from

# Linked sector, demand, constraint, rival explanation, observation, keywords
PATHS=[
 (1,"가속기를 한 랙에 더 많이 설치","발열이 커지면서 냉각 설비가 가동 시점을 제한","저전력 칩과 랙 분산으로 추가 설비를 피할 수 있음","랙당 전력과 액체 냉각 장비 주문을 함께 비교","thermal|cooling|power density|power consumption"),
 (9,"데이터센터의 전력 인입 지연","상시 전원과 저장 설비 확보 비용 상승","전력망 연결이 빨라지면 자체 저장 필요 감소","계통 연결 대기 기간과 실제 저장장치 발주","grid|power supply|energy storage"),
 (0,"에이전트가 처리하는 작업 증가","추론용 메모리와 칩 사이의 전송 용량 부족 가능성","작은 모델과 캐시가 호출당 연산 비용을 낮춤","작업당 연산량과 메모리 조달액","memory|inference|accelerator"),
 (8,"환자 조건을 세분화한 치료제 개발","적합 환자를 가려낼 진단과 검사비 보상이 필요","기존 검사만으로 환자를 선별할 수도 있음","동반진단 채택 건수와 실제 급여 지급","diagnostic|biomarker|screening"),
 (0,"양자 시스템을 여러 모듈로 확장","제어 회로와 장비 간 연결 정확도가 제약","집적화로 외부 연결 부품 수가 줄어듦","오류율과 제어 부품 원가","control electronics|interconnect|photonics"),
 (2,"여러 공장에 로봇 도입","작업 변경 시 소프트웨어 재설정과 권한 관리 비용 증가","장비 업체가 프로그램을 무상으로 묶어 제공","공장당 소프트웨어 유료 갱신액","software|integration|access control"),
 (2,"위성 영상과 통신 데이터 증가","원본을 고객 업무에 맞게 처리하는 분석 비용 확대","고객이 직접 처리하면 외부 분석 수요가 제한","영상 판매와 반복 분석 계약의 성장률","analytics|data processing|cloud"),
 (0,"차량 안에서 실시간 판단 증가","전력과 발열 한도 안의 연산 성능 확보 필요","차종 통합으로 연산 장치 수가 줄어듦","양산 차량당 연산 부품 매출","processor|semiconductor|compute"),
 (2,"의료 AI의 병원 도입 확대","기록 연동과 접근 통제 부담 증가","기존 전자의무기록 업체가 기능을 흡수","시범 도입 후 유료 통합 계약 전환","workflow|interoperability|cybersecurity"),
 (5,"저장 설비 생산 규모 확대","일정한 품질을 위한 검사 자동화 수요 증가","수요 둔화로 생산 라인 투자가 연기","실제 가동률과 자동 검사 장비 발주","inspection|automation|quality control"),
]
BOARDS={3:("BEAM","beamtherapeutics"),5:("Agility Robotics","agilityrobotics"),
        7:("Waymo","waymo"),9:("Peak Energy","peakenergy"),0:("ALAB","asteralabs"),1:("CRWV","coreweave"),2:("NET","cloudflare"),
        4:("IONQ","ionq"),6:("RKLB","rocketlab"),8:("NTRA","natera")}


ROLES={3:"clinical|regulatory|manufacturing|trial",5:"robot|control|automation|mechanical",
       7:"autonomous|rider|vehicle|perception|simulation",9:"energy|battery|storage|power|electrical",0:"signal integrity|interconnect|connectivity|serdes|pcie",1:"power|cooling|electrical|energy",2:"access|identity|security|inference",4:"quantum|photonics",6:"satellite|ground systems|spacecraft",8:"reimbursement|clinical|billing"}

def hiring(index,day,get):
    ticker,board=BOARDS[index]
    jobs=json.loads(get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"))["jobs"]
    seen=set()
    items=[]
    for j in jobs:
        title=j["title"]
        posted=(j.get("first_published") or "")[:10]
        if not posted or not 0<=(day-dt.date.fromisoformat(posted)).days<=60:
            continue
        if not re.search(ROLES[index],title,re.I) or title.lower() in seen:
            continue
        if not str(j["id"]).isdigit():
            continue
        seen.add(title.lower())
        items.append(dict(date=posted,title=title[:150],url=f"https://job-boards.greenhouse.io/{board}/jobs/{j['id']}"))
    return dict(ticker=ticker,date=str(day),count=len(items),items=sorted(items,key=lambda x:x["date"],reverse=True)[:3])


def classify(line):
    if not re.search(r"shortages?|supply constraints?|capacity constraints?|lead times?|supply disruptions?|bottlenecks?",line,re.I):
        return None
    if re.search(r"\b(may|might|could|would|potential|risk|if|expect|anticipate|possible|should)\b",line,re.I):
        return "가능성 언급"
    if re.search(r"\b(eased|resolved|improved|shortened|no|not|normaliz\w*|alleviated)\b",line,re.I):
        return "완화·부정 표현"
    if re.search(r"\b(experienced|faced|impacted|affected|extended|lengthened|delayed|constrained)\b",line,re.I):
        return "차질 경험 표현"
    return "문맥 확인"


def earnings(cik,day,get):
    from lxml import html
    filings=json.loads(get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"))["filings"]["recent"]
    for i,form in enumerate(filings["form"]):
        if form!="8-K" or "2.02" not in filings["items"][i].replace(" ","").split(","):
            continue
        date=filings["filingDate"][i]
        if not 0<=(day-dt.date.fromisoformat(date)).days<=150:
            continue
        acc=filings["accessionNumber"][i].replace("-","")
        name=filings["primaryDocument"][i]
        if not acc.isdigit() or not re.fullmatch(r"[\w.-]+\.html?",name):
            continue
        base=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/"
        doc=html.fromstring(get(base+name))
        links=[v for v in doc.xpath("//a/@href") if re.fullmatch(r"[\w.-]+\.html?",v,re.I)
               and re.search(r"99[._-]?1|pr\.htm|earnings|pressrelease",v,re.I)]
        result=dict(date=date,url=base+name)
        if links:
            result["release"]=base+links[0]
            lines=sentences_from(get(result["release"]))
            for s in lines:
                kind=classify(s)
                if kind:
                    result.setdefault("signals",{}).setdefault(kind,s)
            result["lines"]=lines
        return result
    return {"missing":True}


def update(data,universe,get=download):
    state=data.get("dailyReview",{})
    if state.get("paused") or not state.get("results"):
        return
    day=dt.date.fromisoformat(state["date"])
    index=state["index"]
    ids={r["acc"]:r["cik"] for r in universe["rows"]}
    rows=state["results"]
    last=state["bySector"][state["sector"]]
    if index in BOARDS and "hiring" not in last:
        try:
            last["hiring"]=hiring(index,day,get)
        except Exception:
            last["hiring"]={"error":True}
    pending=[r for r in rows if "earnings" not in r and r["acc"] in ids and r.get("releaseTries",0)<2]
    start=time.monotonic()
    for row in sorted(pending,key=lambda r:r.get("releaseTries",0))[:3]:
        if (time.monotonic()-start>85 or data.get("sourceHealth",{}).get("sec",{}).get("stopped")
                or (get is download and sec.stopped())):
            break
        row["releaseTries"]=row.get("releaseTries",0)+1
        try:
            report=earnings(ids[row["acc"]],day,get)
            lines=report.pop("lines",[])
            report["constraints"]=mine(lines)
            report["match"]=next((s for s in lines if re.search(PATHS[index][-1],s,re.I)),None)
            row["earnings"]=report
        except Exception as e:
            print(row["ticker"],type(e).__name__)
    last["results"]=rows
    for i,group in enumerate(data["sectors"]):
        target,driver,limit,counter,check,terms=PATHS[i]
        other=data["sectors"][target]["name"]
        group["chain"]=dict(target=other,driver=driver,limit=limit,counter=counter,check=check)
        for key,sector in [("origin",group["name"]),("destination",other)]:
            snapshot=state["bySector"].get(sector,{})
            found=[]
            for r in snapshot.get("results",[]):
                a=r.get("annual",{})
                line=next((p["text"] for p in a.get("evidence",[]) if re.search(terms,p["text"],re.I)),None)
                if line:
                    found.append(dict(ticker=r["ticker"],text=line,url=a["url"],date=a["filed"]))
            group["chain"][key]=dict(date=snapshot.get("date"),items=found[:2])


if __name__=="__main__":
    path=Path("site/data/dashboard.json")
    data=json.loads(path.read_text())
    update(data,json.loads(path.with_name("hidden.json").read_text()))
    if sec.stopped():
        data.setdefault("sourceHealth",{}).setdefault("sec",{})["stopped"]=sec.stopped()
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False))
    tmp.replace(path)
