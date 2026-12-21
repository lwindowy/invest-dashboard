"""Locate historical earnings outlooks in the issuer's own SEC exhibits.
Use the shared SEC stop flag. One dated item per daily refresh, no text stored.
"""
from datetime import date
import re

import financials
from research_signals import GUIDES, ACC
import sec


def revenue_ranges(text):
    """Only explicit revenue outlook syntax. Never parse actuals or consensus estimates."""
    body = ' '.join(text.replace(',', '').split())
    results = set()
    for match in re.finditer(r'Revenue is expected to be \$([\d.]+) billion,? plus or minus ([\d.]+)%', body, re.I):
        center, radius = map(float, match.groups())
        if center > 0 and 0 < radius < 100:
            results.add((round(center*(100-radius)*10, 3), round(center*(100+radius)*10, 3)))
    for match in re.finditer(r'(?<!commercial )(?<!government )Revenue (?:of )?between \$([\d.]+) (?:million |billion )?(?:and|to|[-–—]) \$([\d.]+) (million|billion)', body, re.I):
        low, high, scale = match.groups()
        unit = 1000 if scale.lower() == 'billion' else 1
        if 0 < float(low) <= float(high):
            results.add((round(float(low)*unit, 3),round(float(high)*unit, 3)))
    return results


def exhibit(cik, issued, low, high):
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
    if (low,high) in revenue_ranges(content):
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
            if record.get('day','')<=day:
                receipts[key]=record
            if not receipts.get(key,{}).get('url'):
                queue.append((receipts.get(key,{}).get('day',''),key,cik,issued,low,high))
    if not queue or sec.stopped() or any(x.get('day')==day for x in receipts.values()):
        return receipts
    last,key,cik,issued,low,high=min(queue)
    if last and (today-date.fromisoformat(last)).days<30:
        return receipts
    receipts[key]=dict(day=day)
    try:
        url=exhibit(cik,issued,low,high)
        if url:
            receipts[key]['url']=url
    except Exception as exc:
        receipts[key]['error']=type(exc).__name__
    return receipts
