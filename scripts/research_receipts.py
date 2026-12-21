"""Locate historical earnings outlooks in the issuer's own SEC exhibits.
Use the shared SEC stop flag. One dated item per daily refresh, no text stored.
"""
from datetime import date
import re

import financials
import management_guidance as guidance
from research_signals import GUIDES, ACC
import sec


def exhibit(cik, issued, end, low, high):
    ticker = next((t for t, (number, _) in guidance.ISSUERS.items() if str(number) == str(cik)), None)
    if not ticker:
        return None
    matches = [f for f in sec.recent(cik) if f['form']=='8-K' and '2.02' in (f['items'] or '').split(',')
               and f['reportDate']==issued and 0 <= (date.fromisoformat(f['filingDate'])-date.fromisoformat(issued)).days<=7]
    if len(matches)!=1 or not ACC.fullmatch(matches[0]['accessionNumber']):
        return None
    acc=matches[0]['accessionNumber']
    base=f"{sec.ARCHIVE}/{cik}/{acc.replace('-', '')}"
    index=sec.get(f'{base}/{acc}-index.html', timeout=5).text
    names=[]
    for line in re.findall(r'(?is)<tr[^>]*>(.*?)</tr>',index):
        cells=[re.sub(r'<[^>]+>','',s).strip() for s in re.findall(r'(?is)<td[^>]*>(.*?)</td>',line)]
        if len(cells)>=4 and cells[3]=='EX-99.1' and re.fullmatch(r'[\w-][\w.-]*\.html?',cells[2],re.I):
            names.append(cells[2])
    if len(names)!=1:
        return None
    url=base+'/'+names[0]
    content=financials.strip_html(sec.get(url,timeout=5).text)
    if ("quarter", [issued, end, low, high, url]) in guidance.extract(ticker, int(cik), issued, url, content):
        return url


def refresh(old,today):
    day=str(today)
    queue=[]
    receipts={}
    for cik, entries in GUIDES.items():
        for issued,end,low,high,*links in entries:
            if links or issued>day:
                continue
            key=f'{cik}/{issued}/{end}/{low}/{high}'
            record=old.get(key,{})
            if record.get('day','')<=day and (not record.get('url') or record.get('periodChecked')):
                receipts[key]=record
            if not receipts.get(key,{}).get('url'):
                queue.append((receipts.get(key,{}).get('day',''),key,cik,issued,end,low,high))
    if not queue or sec.stopped() or any(x.get('day')==day for x in receipts.values()):
        return receipts
    last,key,cik,issued,end,low,high=min(queue)
    if last and (today-date.fromisoformat(last)).days<30:
        return receipts
    receipts[key]=dict(day=day)
    try:
        url=exhibit(cik,issued,end,low,high)
        if url:
            receipts[key]['url']=url
            receipts[key]['periodChecked']=True
    except Exception as exc:
        receipts[key]['error']=type(exc).__name__
    return receipts
