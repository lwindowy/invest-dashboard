"""Out-of-period check of advance balances versus next reported revenue growth.
Only Q1 -> Q2 and Q2 -> Q3; no annual-minus-YTD approximation.
"""
from collections import defaultdict
import json
from pathlib import Path
from statistics import median
import sys


def collect(compact, cash):
    import duckdb
    db = duckdb.connect(config={'threads': 3, 'memory_limit':'1500MB'})
    db.execute("SET enable_progress_bar=false")
    db.execute("""CREATE TEMP TABLE sales AS
        SELECT cik, adsh, sic, ending, submitted, fp, v1_1_0 rev, v1_1_1 base
        FROM read_parquet(?) WHERE form='10-Q' AND fp IN ('Q1','Q2','Q3')
         AND submitted BETWEEN ending AND ending+90
         AND submitted <= DATE '2026-09-30'
        QUALIFY count(*) OVER (PARTITION BY cik,ending)=1""", [str(compact)])
    db.execute("""CREATE TEMP TABLE balances AS
        SELECT s.cik,s.ending,s.fp,s.submitted,s.sic,s.rev,s.base,min(p.tag) tag,min(p.value) amount
        FROM sales s JOIN read_parquet(?) p ON p.cik=s.cik AND p.adsh=s.adsh
          AND s.ending=p.period AND p.period_end=p.period AND p.form='10-Q' AND p.fp=s.fp
        WHERE p.uom='USD' AND p.qtrs=0 AND p.tag IN ('DeferredRevenueCurrent','ContractWithCustomerLiabilityCurrent')
        GROUP BY ALL HAVING count(distinct p.tag)=1 AND count(distinct p.value)=1 AND min(p.value)>=0
          AND isfinite(min(p.value))""", [sorted(str(f) for f in cash.glob('fundamentals_*.parquet'))])
    return db.sql("""WITH pairs AS (
        SELECT a.*, b.amount old FROM balances a JOIN balances b
          ON a.cik=b.cik AND a.tag=b.tag AND a.fp=b.fp AND b.submitted<a.submitted
          AND a.ending-b.ending BETWEEN 355 AND 375
        WHERE a.submitted BETWEEN DATE '2022-01-01' AND DATE '2025-12-31'
          AND a.fp IN ('Q1','Q2') AND a.base>0 AND a.rev>0 AND b.amount>0
        QUALIFY count(*) OVER (PARTITION BY a.cik,a.ending)=1
      )
      SELECT a.cik,a.sic,year(a.submitted),a.amount/a.old-a.rev/a.base gap,
             CASE WHEN count(f.adsh)=1 AND min(f.base)>0 AND min(f.rev)>=0
             THEN 100*(min(f.rev)/min(f.base)-a.rev/a.base) END acceleration, a.ending, 100*(a.rev/a.base-1), a.submitted
      FROM pairs a LEFT JOIN sales f ON f.cik=a.cik AND f.submitted>a.submitted
        AND f.ending-a.ending BETWEEN 75 AND 105 AND f.ending>a.submitted
        AND ((a.fp='Q1' AND f.fp='Q2') OR (a.fp='Q2' AND f.fp='Q3'))
      GROUP BY a.cik,a.sic,a.ending,a.submitted,a.amount,a.old,a.rev,a.base""").fetchall()


def match_pairs(group):
    # Match without seeing the outcomes. Each control is used once within this comparison.
    bins = defaultdict(list)
    for r in group:
        bins[r[1]].append(r)
    pairs = []
    for bucket in bins.values():
        controls = [r for r in bucket if r[3] <= 0]
        for row in sorted((r for r in bucket if r[3] > 0), key=lambda r:(r[7], r[0])):
            eligible = [x for x in controls if x[0] != row[0] and abs(x[6]-row[6]) <= 5
                        and abs((x[5]-row[5]).days)<=31 and abs((x[7]-row[7]).days)<=31]
            if eligible:
                peer = min(eligible,key=lambda x:(abs(x[6]-row[6]),x[0]))
                controls.remove(peer)
                pairs.append((row,peer))
    return pairs


def matched(group):
    pairs = match_pairs(group)
    differences = [a[4]-b[4] for a,b in pairs if a[4] is not None and b[4] is not None]
    return dict(total=len(pairs), n=len(differences), ahead=sum(x>0 for x in differences),
                median=round(median(differences),2) if differences else None)


def compare(rows):
    from industry_scan import industry

    def stats(group):
        known = [x[4] for x in group if x[4] is not None]
        return dict(total=len(group), n=len(known), issuers=len({x[0] for x in group}),
                    faster=sum(v>0 for v in known),
                    median=round(median(known),2) if known else None)
    groups = defaultdict(list)
    for row in rows:
        name=industry(row[1])
        if name in ('기타','업종 미확인','금융·부동산'):
            continue
        for key in ('전체',name,str(row[2])):
            groups[key].append(row)
    out={}
    for k,group in sorted(groups.items()):
        halves = [stats([r for r in group if (r[3]>0)==condition]) for condition in (True,False)]
        if min(x['n'] for x in halves)>=20:
            out[k]=dict(halves=halves, matched=matched(group))
    return out


if __name__=='__main__':
    study = compare(collect(Path(sys.argv[1]), Path(sys.argv[2])))
    Path(sys.argv[3]).write_text(json.dumps(study,ensure_ascii=False,allow_nan=False,indent=2)+'\n')
