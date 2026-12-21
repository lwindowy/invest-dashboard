"""Offline SEC replay. No requests and no lookup in today's company directory.

Attach diluted shares, balances, issuer filenames and additional capital
allocation fields to the existing frozen inflection_replay.py raw panel.
Only exact filings, consolidated units and unambiguous values are admitted.
"""

import argparse
from pathlib import Path

DILUTED = "WeightedAverageNumberOfDilutedSharesOutstanding"
BALANCE = {"equity": "StockholdersEquity", "cash": "CashAndCashEquivalentsAtCarryingValue"}
EXTRA_BALANCE = {"receivables": "AccountsReceivableNetCurrent", "inventory": "InventoryNet"}
FLOW = {
    "buyback": "PaymentsForRepurchaseOfCommonStock",
    "dividends": "PaymentsOfDividends",
    "rnd": "ResearchAndDevelopmentExpense",
}


def augment(compact, archive, quarterly, output):
    import duckdb

    db = duckdb.connect()
    db.execute("SET threads=3")
    db.execute("SET memory_limit='3GB'")
    db.execute("CREATE TABLE base AS SELECT * FROM read_parquet(?)", [str(compact)])

    def unique(tag, q):
        return (
            f"CASE WHEN min(v) FILTER (tag='{tag}' and q={q})="
            f"max(v) FILTER (tag='{tag}' and q={q}) THEN min(v) FILTER (tag='{tag}' and q={q}) END"
        )

    first = [
        *(f"{unique(tag, 0)} AS {k}" for k, tag in BALANCE.items()),
        *(f"{unique(DILUTED, n)} AS diluted{n}" for n in range(1, 5)),
    ]
    tags = ",".join(f"'{t}'" for t in [DILUTED, *BALANCE.values()])
    more = [
        *(f"{unique(tag, 0)} AS {k}" for k, tag in EXTRA_BALANCE.items()),
        *(f"{unique(tag, q)} AS {k}{q}" for k, tag in FLOW.items() for q in range(1, 5)),
    ]
    tags2 = ",".join(f"'{t}'" for t in [*FLOW.values(), *EXTRA_BALANCE.values()])
    raws = sorted((Path(archive) / "sub").glob("20??q?.tsv.gz"))
    for i, sub in enumerate(raws):
        op = "CREATE TABLE meta AS " if i == 0 else "INSERT INTO meta "
        db.execute(
            op
            + """SELECT adsh,try_cast(cik AS BIGINT) cik,instance,name
            FROM read_csv(?, delim='\t', quote='', all_varchar=true)
            WHERE form IN ('10-Q','10-K')""",
            [str(sub)],
        )
        op = "CREATE TABLE extra AS " if i == 0 else "INSERT INTO extra "
        db.execute(
            op
            + f"""
           WITH raw AS (
             SELECT n.adsh,n.tag,try_cast(n.qtrs AS INTEGER) q,try_cast(n.value AS DOUBLE) v
             FROM read_csv(?, delim='\t', quote='', all_varchar=true) n JOIN base b USING(adsh)
             WHERE n.tag IN ({tags}) AND starts_with(n.version,'us-gaap/')
             AND n.segments IS NULL AND n.coreg IS NULL AND n.uom=if(n.tag='{DILUTED}','shares','USD')
             AND try_strptime(n.ddate,'%Y%m%d')::DATE=b.ending)
           SELECT adsh,{",".join(first)} FROM raw WHERE isfinite(v) GROUP BY adsh
        """,
            [str(Path(archive) / "num" / sub.name)],
        )
    for i, file in enumerate(sorted(Path(quarterly).glob("fundamentals_*.parquet"))):
        op = "CREATE TABLE capital AS " if i == 0 else "INSERT INTO capital "
        db.execute(
            op
            + f"""
            WITH raw AS (
             SELECT p.adsh,p.tag,p.qtrs AS q,p.value AS v
             FROM read_parquet(?) p JOIN base b ON p.adsh=b.adsh AND try_cast(p.cik AS BIGINT)=b.cik
                  AND p.form=b.form AND p.period=b.ending AND p.fp=b.fp
             WHERE p.tag IN ({tags2}) AND p.uom='USD' AND p.period_end=b.ending AND isfinite(p.value))
            SELECT adsh,{",".join(more)} FROM raw GROUP BY adsh""",
            [str(file)],
        )
    db.execute("""CREATE TABLE enriched AS SELECT * FROM base JOIN meta USING(adsh,cik)
                  LEFT JOIN extra USING(adsh) LEFT JOIN capital USING(adsh)""")
    n, check, distinct, found = (
        db.execute("""SELECT (select count(*) from base),count(*),count(distinct adsh),count(diluted1)
                 FROM enriched""").fetchall()[0]
    )
    if not (n == check == distinct and found > 100000):
        raise ValueError((n, check, distinct, found))
    print(n, found, "reports and quarterly share counts")
    db.sql("SELECT * FROM enriched ORDER BY submitted,adsh").write_parquet(str(output))
    db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("compact", "archive", "quarterly", "output"):
        parser.add_argument(key, type=Path)
    augment(**vars(parser.parse_args()))
