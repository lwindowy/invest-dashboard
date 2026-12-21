"""Offline 156-week study. Preserve every entry and separate provisional exit terms."""
import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re
from statistics import median

from inflection_panel import closes, EARLY_HASH, instances, screen, DAILY
from inflection_replay import filings, observations, followup

ROOT = Path(__file__).resolve().parents[1]
TERMS = ROOT / 'config/exit_terms.json'


def exits(items):
    result = {}
    for t, cik, day, amount, reason in items:
        if (not re.fullmatch('[A-Z]{1,5}', t) or type(cik) is not int or cik <= 0
                or (t, cik) in result or type(amount) not in (float, int) or not 0 <= amount < 1e6
                or not reason or (amount == 0) != (reason == '기존 보통주 소각')):
            raise ValueError('invalid exit term')
        result[t, cik] = (date.fromisoformat(day), amount, reason)
    return result


def monthly_dates(start):
    # Start and finish at the actual 156-week endpoints. Use the first trading Friday in between.
    points = [start]
    for i in range(1,36):
        year, month = divmod(start.month-1+i,12)
        first = date(start.year+year,month+1,1)
        day = first+timedelta(days=(4-first.weekday())%7)
        if str(day) in ('2025-07-04','2026-04-03','2026-07-03'):
            day += timedelta(days=7)
        points.append(day)
    return points+[start+timedelta(weeks=156)]


def trace(t, start, prices, event=None, amount=None):
    peak = previous = prices[start][t]
    worst = 0
    for day in monthly_dates(start)[1:]:
        settled = event is not None and day >= event
        price = amount if settled else prices[day].get(t)
        if price is None:
            return dict(status='interrupted', stop=str(day))
        if not settled and not 0.25 < price/previous < 4:
            return dict(status='jump', stop=str(day))
        previous = price
        peak = max(peak, price)
        worst = min(worst, 100*(price/peak-1))
        if settled:
            break
    return dict(drawdown=round(worst,2))


def outcome(item, start, prices, history, identity, terms):
    end = start + timedelta(weeks=156)
    t, cik, first = item['t'], item['cik'], item['row']
    p, q = prices[start], prices[end]
    result = dict(t=t, cik=cik, acc=first['acc'], signal=first['signal'] or '', sic=first['sic'],
                  quality=first['clear'] == 8, clue=bool(item['clue']), entry=p[t])
    term = terms.get((t, cik))
    if term and start < term[0] <= end:
        if t in q:
            return dict(result, status='conflict')
        day, value, reason = term
        result.update(status='cash' if value else 'cancel', event=str(day), reason=reason)
    else:
        if t not in q:
            return dict(result, status='absent')
        prev = first
        chain = []
        for year in (1, 2, 3):
            f = followup(first, history, year)
            if not f or not prev['filed'] < f['filed'] <= end:
                return dict(result, status='filing')
            if identity.get((cik, f['acc'], f['end'])) != t:
                return dict(result, status='identity')
            if (prev.get('shares') or 0) <= 0 or prev['shares'] != f.get('previousShares'):
                return dict(result, status='basis')
            prev = f
            chain.append(f['acc'])
        value = q[t]
        result.update(status='close', chain=chain)
    # A zero payout implies a complete loss even when trading stopped before cancellation.
    path = (dict(drawdown=-100) if result['status']=='cancel'
            else trace(t, start, prices, term[0] if 'event' in result else None, value))
    if 'status' in path:
        return {**result, **path}
    return dict(result, **path, final=value, gain=round(100*(value/p[t]-1), 4))


def summarize(rows, spy):
    known = [x['gain'] for x in rows if 'gain' in x]
    n = len(rows)
    beats = sum(x > spy for x in known)
    def mid(values):
        return round(median(values), 2) if values else None
    return dict(total=n, known=len(known), beats=beats, losses=sum(v < 0 for v in known),
                exits=sum(r['status'] in ('cash', 'cancel') for r in rows),
                survivors=mid([r['gain'] for r in rows if r['status']=='close']),
                drawdown=mid([r['drawdown'] for r in rows if 'drawdown' in r]),
                median=mid(known), mean=round(sum(known)/len(known), 2) if known else None,
                floor=round((sum(known)-100*(n-len(known)))/n, 2) if n else None,
                low=round(100*beats/n, 2) if n else None,
                high=round(100*(beats+n-len(known))/n, 2) if n else None)


def study(rows, ids, identity, prices, terms, start):
    end = start + timedelta(weeks=156)
    history = defaultdict(list)
    for r in rows:
        history[r['cik']].append(r)
    pool = screen(rows, ids, prices[start], start-timedelta(days=3), start, identity)
    samples = [outcome(x, start, prices, history, identity, terms)
               for x in pool if x['t'] in prices[start]]
    spy = round(100*(prices[end]['SPY']/prices[start]['SPY']-1), 4)
    groups = [samples, [r for r in samples if r['signal']], [r for r in samples if not r['signal']],
              [r for r in samples if r['signal'] and r['quality']], [r for r in samples if r['clue']]]
    return dict(start=str(start), end=str(end), spy=spy, pool=len(pool),
                spyDrawdown=trace('SPY',start,prices)['drawdown'],
                missing=dict(Counter(x['status'] for x in samples if 'gain' not in x)),
                stats=[summarize(group,spy) for group in groups], rows=sorted(samples,key=lambda r:r['t']))


def build(compact, directory, sub, daily):
    if hashlib.sha256(directory.read_bytes()).hexdigest() != EARLY_HASH:
        raise ValueError('expected March 2023 SEC list')
    names = json.loads(directory.read_text()).values()
    counts, tickers = (Counter(x[key] for x in names) for key in ('cik_str','ticker'))
    ids = {x['cik_str']: x['ticker'] for x in names if counts[x['cik_str']]==tickers[x['ticker']]==1
           and re.fullmatch('[A-Z]{1,5}',x['ticker'])}
    rows = list(observations(filings(compact)))
    identity = instances(sub)
    terms = exits(json.loads(TERMS.read_text()))
    out = []
    for start in (date(2023,6,9), date(2023,9,8)):
        prices = {day: closes(json.loads((daily/f'thecaliskan-{day}.json').read_text()),day)
                  for day in monthly_dates(start)}
        out.append(study(rows, ids, identity, prices, terms, start))
    return dict(source=DAILY.rsplit('/',1)[0], periods=out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('compact','directory','sub','daily','out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    result = build(args.compact, args.directory, args.sub, args.daily)
    args.out.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',',':'))+'\n')
