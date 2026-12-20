"""Rebuild comparable current customer advances from the research_archive.py mirror."""
import json
import sys
from pathlib import Path

from research_archive import ACC


def extract(folder):
    import duckdb
    files = sorted(str(p) for p in folder.glob("*/*.parquet") if "_202" in p.name)
    con = duckdb.connect(config={"threads": 4})
    con.execute("SET enable_progress_bar=false")
    con.execute("CREATE TABLE amounts(cik INT, acc VARCHAR, filed DATE, ending DATE, tag VARCHAR, amount DOUBLE)")
    for i in range(0, len(files), 300):
        con.execute("""
        INSERT INTO amounts SELECT try_cast(cik AS INT), accession_number, filing_date, report_date,
          concept, try_cast(value AS DOUBLE)
        FROM read_parquet(?,union_by_name=true)
        WHERE dimension='False' AND is_breakdown='False' AND abstract='False'
          AND form IN ('10-Q','10-K') AND statement='balance_sheet' AND period_end=report_date
          AND concept IN ('us-gaap_DeferredRevenueCurrent','us-gaap_ContractWithCustomerLiabilityCurrent')
        """, [files[i:i+300]])
    return con.sql("""SELECT cik, acc, filed, ending, min(tag), min(amount) FROM amounts
                      GROUP BY ALL HAVING count(distinct tag)=1 AND count(distinct amount)=1
                      AND min(amount)>=0 AND isfinite(min(amount)) ORDER BY cik, ending, filed, acc""").fetchall()


def pair(rows):
    history, results = {}, {}
    for cik, acc, filed, end, tag, amount in rows:
        if not cik or not ACC.fullmatch(acc) or not 0 <= (filed-end).days <= 150:
            continue
        earlier = history.setdefault((cik, tag), [])
        matches = [(d, f, a, n) for d, f, a, n in earlier
                   if abs((end-d).days-365) <= 10 and f < filed]
        if len(matches) == 1 and matches[0][-1] > 0:
            d, f, a, n = matches[0]
            results[acc] = [cik, str(end), str(filed), tag.split('_')[1], amount, str(d), str(f), a, n]
        earlier.append((end, filed, acc, amount))
    return results


if __name__ == '__main__':
    raw = pair(extract(Path(sys.argv[1])))
    data = json.loads(Path(sys.argv[2]).read_text())
    output = {r["acc"]: raw[r["acc"]] for r in data["rows"] if r["acc"] in raw}
    Path(sys.argv[3]).write_text(json.dumps(output, sort_keys=True, indent=2)+'\n')
