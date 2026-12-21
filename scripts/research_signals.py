"""Descriptive indicators only. Never change candidate eligibility or public approvals."""
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re
from statistics import median

from review_prices import finite, positive, recent

CONFIG = Path(__file__).resolve().parents[1] / 'config'
ADVANCES = json.loads((CONFIG/'customer_advances.json').read_text())
GUIDES = json.loads((CONFIG/'outlooks.json').read_text())
TAGS = ('ContractWithCustomerLiabilityCurrent', 'DeferredRevenueCurrent')
ACC = re.compile(r'\d{10}-\d{2}-\d{6}')
# PaymentsToAcquirePropertyPlantAndEquipment, comparative in the SAME 10-Q.
BUYERS = {
    'MSFT': (789019, '0001193125-26-436133', 3, 39367, 19394),
    'META': (1326801, '0001628280-26-066773', 9, 83055, 48308),
    'GOOGL': (1652044, '0001652044-26-000084', 9, 131953, 63596)
}


def change(now, old):
    return round(100*(now/old-1), 2)


def read_live(gaap, row, today, tags=TAGS):
    """Only period-end USD balances in original reports. No refiled comparatives."""
    records = []
    for tag in tags:
        for x in gaap.get(tag, {}).get('units', {}).get('USD', []):
            if (x.get('start') or x.get('form') not in ('10-Q','10-K') or not finite(x.get('val'))
                    or not ACC.fullmatch(x.get('accn') or '')):
                continue
            try:
                filed, end = (date.fromisoformat(x[k]) for k in ('filed','end'))
            except (ValueError, KeyError, TypeError):
                continue
            if filed <= today and 0 <= (filed-end).days <= 150:
                records.append((tag, str(end), str(filed), x['accn'], x['val']))
    current = {x for x in records if x[1] == row['end'] and x[3] == row['acc']}
    if len(current) != 1:
        return None
    tag, end, filed, _, amount = current.pop()
    before = {x for x in records if x[0] == tag and x[2] < filed
              and abs((date.fromisoformat(end)-date.fromisoformat(x[1])).days-365) <= 10}
    if len(before) == 1:
        _, previous, old_date, acc, old = before.pop()
        return [row['cik'], end, filed, tag, amount, previous, old_date, acc, old]


def demand(row, live, today):
    values = live or ADVANCES.get(row['acc'])
    if not isinstance(values,list) or len(values)!=9:
        return None
    cik, end, filed, tag, amount, previous, old_date, acc, old = values
    try:
        a, b, c, d = map(date.fromisoformat, (end, filed, previous, old_date))
    except (ValueError, TypeError):
        return None
    if (row['cik'] != cik or row['end'] != end or tag not in TAGS or not ACC.fullmatch(acc)
            or acc == row['acc'] or not recent(filed,today,150) or not 0 <= (b-a).days <= 150
            or not 0 <= (d-c).days <= 150 or abs((a-c).days-365)>10 or not positive(old)
            or not finite(amount) or amount < 0 or not finite(row.get('growth'))):
        return None
    rate = change(amount,old)
    return dict(filed=filed, tag=tag, amount=amount, old=old, previous=previous, previousAcc=acc,
                oldFiled=old_date, rate=rate, gap=round(rate-row['growth'],2), live=bool(live))


def execution(row, company, today, guides=None, receipts=None):
    """One initial forecast per fiscal quarter. Source-linked and tentative series stay separate."""
    if row['cik'] != company.get('cik') or company.get('currency')!='USD':
        return []
    entries = (GUIDES if guides is None else guides).get(str(row['cik']), [])
    quarters = defaultdict(list)
    for q in company.get('quarterly', []):
        quarters[q.get('end')].append(q)
    seen, results = set(), []
    for issued, end, low, high, *links in sorted(entries):
        if (issued > str(today) or end in seen or not 1 <= (date.fromisoformat(end)-date.fromisoformat(issued)).days <= 115
                or not positive(low) or not positive(high) or low > high):
            continue
        prefix = f"https://www.sec.gov/Archives/edgar/data/{row['cik']}/"
        key = f"{row['cik']}/{issued}/{end}/{low}/{high}"
        proof = (receipts or {}).get(key, {})
        if (not links and issued <= proof.get('day','') <= str(today)
                and re.fullmatch(re.escape(prefix)+r'\d{18}/[\w.-]+\.html?',proof.get('url',''))):
            links = [proof['url']]
        if links and not links[0].startswith(prefix):
            continue
        seen.add(end)
        url = links[0] if links else (f"https://www.sec.gov/edgar/search/#/dateRange=custom&ciks={row['cik']:010d}"
                                      f"&startdt={issued}&enddt={issued}&forms=8-K")
        result = dict(issued=issued, end=end, low=low, high=high, url=url, linked=bool(links))
        result['state'] = 'pending' if end >= str(today) else 'unknown'
        if end < str(today) and end <= row['end'] and len(quarters[end])==1:
            actual = quarters[end][0].get('revenue')
            if finite(actual) and actual >= 0:
                actual /= 1e6
                result.update(actual=actual, error=change(actual,(low+high)/2),
                              state='below' if actual<low else 'above' if actual>high else 'inside')
        results.append(result)
    return results


def sectors(rows, today):
    groups = defaultdict(list)
    buyers = []
    for r in rows:
        if r.get('sic') and r['industry'] not in ('업종 미확인','금융·부동산','기타'):
            groups[r['industry']].append(r)
        if r['t'] in BUYERS:
            cik, acc, months, amount, old = BUYERS[r['t']]
            book = r.get('book', {})
            filed = book.get('archive',{}).get('filed')
            if (r['acc']==acc and r['cik']==cik and recent(filed,today,150)
                    and book.get('ytd',{}).get('capex')==amount*1e6):
                buyers.append(dict(t=r['t'],cik=cik,acc=acc,end=r['end'],filed=filed,
                                   months=months,amount=amount,old=old,rate=change(amount,old)))
    summary = {}
    for name, members in groups.items():
        paired = [(r, r['demand']) for r in members if r.get('demand')]
        if len(paired)<5:
            continue
        summary[name] = dict(n=len(paired), total=len(members), positive=sum(d['rate']>0 for _,d in paired),
                             ahead=sum(d['gap']>0 for _,d in paired),
                             rate=round(median(d['rate'] for _,d in paired),2),
                             sales=round(median(r['growth'] for r,_ in paired),2),
                             start=min(r['end'] for r,_ in paired), end=max(r['end'] for r,_ in paired))
    return dict(groups=summary, buyers=buyers)
