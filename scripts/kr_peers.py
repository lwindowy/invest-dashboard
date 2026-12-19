"""Supplementary Korean comparisons. Never send these rows to EDGAR or approvals."""
import calendar
import datetime as dt
import json
import math
from urllib.request import urlopen

GROUPS=[
 [('005930','삼성전자','메모리'),('000660','SK하이닉스','메모리')],
 [('267260','HD현대일렉트릭','변압기'),('010120','LS ELECTRIC','전력 설비')],
 [('035420','NAVER','AI 서비스'),('018260','삼성SDS','기업용 클라우드')],
 [('207940','삼성바이오로직스','위탁 생산'),('068270','셀트리온','바이오의약품')],
 [],
 [('454910','두산로보틱스','협동로봇'),('277810','레인보우로보틱스','로봇 플랫폼')],
 [('462350','이노스페이스','발사 서비스')],
 [('012330','현대모비스','자동차 부품'),('204320','HL만도','차량 제어')],
 [('328130','루닛','의료 AI'),('214150','클래시스','의료기기')],
 [('373220','LG에너지솔루션','배터리'),('006400','삼성SDI','배터리')]]

def read(code):
    with urlopen(f"https://m.stock.naver.com/api/stock/{code}/finance/quarter",timeout=8) as r:
        return json.load(r)

def compare(index,today,get=read):
    group=GROUPS[index]
    out=dict(date=str(today),attempted=len(group),items=[])
    for code,name,role in group:
        try:
            info=get(code)["financeInfo"]
            if info["itemCode"]!=code:
                continue
            dates=[x["key"] for x in info["trTitleList"] if x["isConsensus"]=="N"]
            end=max(dates)
            prev=str(int(end)-100)
            month = dt.datetime.strptime(end, "%Y%m").date()
            closing = month.replace(day=calendar.monthrange(month.year, month.month)[1])
            if prev not in dates or not 28 <= (today - closing).days <= 180:
                continue
            table={x["title"]:x["columns"] for x in info["rowList"]}
            def value(key,date):
                n=float(table[key][date]["value"].replace(",",""))
                if not math.isfinite(n):
                    raise ValueError()
                return n
            sales,base=value("매출액",end),value("매출액",prev)
            if min(sales,base)<=0:
                continue
            out["items"].append(dict(code=code,name=name,role=role,period=end,
                growth=round((sales/base-1)*100,1),margin=round(value("영업이익",end)/sales*100,1),
                change=round((value("영업이익",end)/sales-value("영업이익",prev)/base)*100,1)))
        except Exception as e:
            print("KR comparison",code,type(e).__name__)
    return out
