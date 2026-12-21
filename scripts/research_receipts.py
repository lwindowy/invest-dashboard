"""Locate historical earnings outlooks in the issuer's own SEC exhibits.
Use the shared SEC stop flag. One dated item per daily refresh, no text stored.
"""
from datetime import date
import re

import financials
import management_guidance as guidance
from management_review import HISTORY
from research_signals import GUIDES, ACC
from review_prices import finite, recent
import sec


def exhibit(cik, issued, end, low, high):
    ticker = next((t for t, (number, _) in guidance.ISSUERS.items() if str(number) == str(cik)), None)
    if not ticker:
        return None
    matches = [f for f in sec.recent(cik) if f['form']=='8-K' and '2.02' in (f['items'] or '').split(',')
               and f['reportDate']==issued and 0 <= (date.fromisoformat(f['filingDate'])-date.fromisoformat(issued)).days<=7]
    if len(matches)!=1 or not ACC.fullmatch(matches[0]['accessionNumber']):
        return None
    document = release(cik, matches[0]["accessionNumber"])
    if document:
        url, content = document
        if ("quarter", [issued, end, low, high, url]) in guidance.extract(ticker, int(cik), issued, url, content):
            return url


def release(cik, acc):
    """Read only one unambiguous primary press release at a verified accession."""
    if not ACC.fullmatch(acc):
        return None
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
    return url, content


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


def follow(updates, receipts, rows, statements, today):
    """Use the daily exhibit slot only when no historical item needed it.

    Never contact a mirror-supplied address. A direct SEC submission must
    identify the issuer and the exact report. No effect on selection.
    """
    day = str(today)
    if (sec.stopped() or any(r.get("day") == day for r in receipts.values())
            or any(r.get("checked") == day for r in updates.values())):
        return
    candidates = []
    for t, (cik, _) in guidance.ISSUERS.items():
        row = rows.get(t)
        if not row or row["cik"] != cik or row.get("scopeConflict"):
            continue
        firm = (statements.get("companies") or {}).get(t) or {}
        if (firm.get("cik") == cik and firm.get("release") and statements.get("fetched") == day
                and not firm.get("stale") and not statements.get("stale")):
            continue
        checked = updates.get(str(cik), {}).get("checked")
        if not recent(checked, today, 6):
            candidates.append((checked or "", t, cik))
    if not candidates:
        return
    _, t, cik = min(candidates)
    out = updates.setdefault(str(cik), {})
    out["checked"] = day
    response = sec.get(f"{sec.SUBMISSIONS}CIK{cik:010d}.json", timeout=5).json()
    if (str(response.get("cik")).lstrip("0") != str(cik) or not isinstance(response.get("tickers"), list)
            or t not in response["tickers"]):
        return
    filings = response["filings"]["recent"]
    columns = [filings[k] for k in ("form", "filingDate", "reportDate", "accessionNumber", "items")]
    if not columns[0] or len({len(c) for c in columns}) != 1:
        return
    row, reports, earnings = rows[t], [], []
    for form, filed, end, acc, items in zip(*columns):
        if not recent(filed, today, 150) or not ACC.fullmatch(acc):
            continue
        if form in ("10-Q", "10-Q/A") and end == row["end"] and end <= filed:
            reports.append((filed, acc, form))
        if form in ("8-K", "8-K/A"):
            codes = {x.strip() for x in (items or "").split(",")}
            if "4.02" in codes:
                return
            if "2.02" in codes and recent(end, date.fromisoformat(filed), 7):
                earnings.append((filed, acc, form))
    history = HISTORY[str(cik)]
    if (len(reports) == 1 and reports[0][1:] == (row["acc"], "10-Q") and finite(row.get("sales"))
            and row["sales"] >= 0 and row["end"] not in history.get("quarter", {}).get("reported", {})):
        out.setdefault("quarterReports", {})[row["end"]] = [row["sales"], reports[0][0], row["acc"]]
    if not earnings or sec.stopped():
        return
    issued, acc, form = max(earnings)
    if form != "8-K" or sum(x[0] == issued for x in earnings) > 1:
        return
    known = [r for k in ("quarter", "year") for r in history.get(k, {}).get("guides", []) + out.get(k, [])]
    if any(r[0] == issued and f'/{acc.replace("-", "")}/' in r[4] for r in known):
        return
    if document := release(cik, acc):
        for kind, entry in guidance.extract(t, cik, issued, *document):
            out.setdefault(kind, []).append(entry)
