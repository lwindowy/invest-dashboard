"""Locate historical earnings outlooks in the issuer's own SEC exhibits.
Use the shared SEC stop flag. One dated item per daily refresh, no text stored.
"""
from collections import defaultdict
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


def pending_years(t, history, out, today):
    """A fiscal year can close both a quarterly range and an annual one."""
    # A missing XBRL tag must not monopolise every subsequent exhibit check.
    if recent(out.get("yearChecked"), today, 45):
        return set()
    missing = set()
    for kind in ("quarter", "year"):
        base = history.get(kind, {})
        reports = out.get(kind+"Reports", {})
        for _, end, *_ in base.get("guides", []) + out.get(kind, []):
            if end in reports or end in base.get("reported", {}) or not recent(end, today, 240):
                continue
            day = date.fromisoformat(end)
            if guidance.fiscal_end(t, day.year, 4) == day:
                missing.add(end)
    return missing


def close_year(row, reports, end, facts):
    """Require the exact companyfacts and submissions accessions. All amounts in USD."""
    if str(facts.get("cik")).lstrip("0") != str(row["cik"]) or len(reports.get(end, [])) != 1:
        return {}
    filed, acc, form = reports[end][0]
    if form != "10-K" or not ACC.fullmatch(str(acc)) or not recent(end, date.fromisoformat(filed), 150):
        return {}
    amounts = facts.get("facts", {}).get("us-gaap", {}).get(row["tag"], {}).get("units", {}).get("USD", [])
    annual, fourth, nine = set(), set(), set()
    for item in amounts:
        finish, start, value = item.get("end"), item.get("start"), item.get("val")
        if (not finite(value) or value < 0 or not recent(start, date.fromisoformat(end), 375)
                or len(reports.get(finish, [])) != 1):
            continue
        doc = reports[finish][0]
        if (item.get("filed"), item.get("accn"), item.get("form")) != doc:
            continue
        length = (date.fromisoformat(finish)-date.fromisoformat(start)).days+1
        if finish == end:
            if 355 <= length <= 375:
                annual.add((start, value))
            if 75 <= length <= 105:
                fourth.add((start, value))
        elif (doc[2] == "10-Q" and doc[0] < filed and doc[1] != acc and ACC.fullmatch(str(doc[1]))
              and 260 <= length <= 285 and recent(finish, date.fromisoformat(doc[0]), 150)
              and 75 <= (date.fromisoformat(end)-date.fromisoformat(finish)).days <= 105
              and (finish != row["end"] or doc[1] == row["acc"])):
            nine.add((start, value, doc[1]))
    if len(annual) != 1:
        return {}
    start, sales = annual.pop()
    results = {"yearReports": [sales, filed, acc]}
    if len(fourth) > 1 or len(nine) > 1:
        return results
    if nine:
        first, prior, other = nine.pop()
        if start == first and prior <= sales and (not fourth or next(iter(fourth))[1] == sales-prior):
            results["quarterReports"] = [sales-prior, filed, acc, other]
    elif fourth:
        amount = fourth.pop()[1]
        if amount <= sales:
            results["quarterReports"] = [amount, filed, acc]
    return results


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
        if firm and firm.get("cik") != cik:
            continue
        watch = (firm.get("release") and statements.get("fetched") == day
                 and not firm.get("stale") and not statements.get("stale"))
        if watch and not pending_years(t, HISTORY[str(cik)], updates.get(str(cik), {}), today):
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
    row, reports, earnings = rows[t], defaultdict(list), []
    for form, filed, end, acc, items in zip(*columns):
        if not recent(filed, today, 365) or not ACC.fullmatch(str(acc)):
            continue
        if form in ("10-Q", "10-Q/A", "10-K", "10-K/A") and recent(end, date.fromisoformat(filed), 365):
            reports[end].append((filed, acc, form))
        if form in ("8-K", "8-K/A") and recent(filed, today, 150):
            codes = {x.strip() for x in (items or "").split(",")}
            if "4.02" in codes:
                return
            if "2.02" in codes and recent(end, date.fromisoformat(filed), 7):
                earnings.append((filed, acc, form))
    history = HISTORY[str(cik)]
    current = reports[row["end"]]
    if (len(current) == 1 and current[0][1:] == (row["acc"], "10-Q") and finite(row.get("sales"))
            and recent(row["end"], date.fromisoformat(current[0][0]), 150)
            and row["sales"] >= 0 and row["end"] not in history.get("quarter", {}).get("reported", {})):
        out.setdefault("quarterReports", {})[row["end"]] = [row["sales"], current[0][0], row["acc"]]
    for end in sorted(pending_years(t, history, out, today), reverse=True):
        if not row.get("tag") or len(reports[end]) != 1 or reports[end][0][2] != "10-K" or sec.stopped():
            continue
        # Use this day's slot for the annual filing instead of an exhibit.
        out["yearChecked"] = day
        facts = sec.get(financials.FACTS.format(cik), timeout=5).json()
        result = close_year(row, reports, end, facts)
        if all(out.get(field, {}).get(end, value) == value for field, value in result.items()):
            for field, value in result.items():
                out.setdefault(field, {})[end] = value
        return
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
