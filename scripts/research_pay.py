"""Join public Item 402(v) numeric facts to independent summary compensation tables.

Offline reproduction only. Accept one principal executive officer for one FY,
one SEC proxy receipt, and an identical SCT total. No compensation estimates.
"""
import argparse
import csv
import json
import math
import re
from datetime import date
from pathlib import Path

PANEL = "tylerq05-maker/ceo-pay-vs-performance@8c244a9bea1fc14bf7a724cc45a91130c02d6dd8"
TABLE = "rayhe/sp500-exec-comp@7f2b7ee2025db332acbb3c54c79b89ace529aa27"
RECEIPTS = "john-friedman/SEC-Filing-Metadata@e8c686ff95d637fb6dd503f1267601533739c5af"
TRANSLATE = {"non-gaap operating income": "조정 영업이익", "non-gaap net income": "조정 순이익",
             "stock price": "주가", "revenue": "매출", "net income": "순이익", "adjusted eps": "조정 주당이익"}


def proxies(metadata):
    import duckdb
    db = duckdb.connect()
    rows = db.execute("""
        SELECT try_cast(e.entity_cik AS BIGINT), try_strptime(f.filing_date,'%Y%m%d')::DATE,
               f.accession, f.type
        FROM read_parquet(?,union_by_name=true) AS f
        JOIN read_parquet(?,union_by_name=true) AS e USING (accession)
        WHERE f.type IN ('DEF 14A','DEF 14A/A') AND e.entity_role='filer'
        ORDER BY f.filing_date, f.accession
    """, [str(metadata / "**" / ("*" + table + "_part*.parquet")) for table in ("filings", "entities")])
    records = {}
    for cik, stamp, acc, form in rows.fetchall():
        if stamp and cik and re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc):
            records[cik] = (str(stamp), acc, form)
    db.close()
    return records


def record(annual, table, receipt):
    if not receipt or not table or receipt[2] != "DEF 14A":
        return
    filed, acc, _ = receipt
    cik = int(annual["cik"])
    total, adjusted = (float(annual[k] or "nan") for k in ("ceo_sct_total", "ceo_cap"))
    end = date.fromisoformat(annual["end"])
    expected = f'https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace("-", "")}/'
    if (not math.isfinite(total) or not math.isfinite(adjusted) or total <= 0
            or not 0 <= (date.fromisoformat(filed) - end).days <= 365
            or annual["n_peos"] != "1.0" or annual["multi_peo_year"] != "False"
            or annual["sct_zero_inferred"] != "False"
            or int(table["cik"]) != cik or annual["ticker"] != table["ticker"]
            or table.get("total_compensation") != total or table.get("filing_date") != filed
            or not str(table.get("filing_url")).startswith(expected)):
        return
    officers = [o for o in table.get("executives", [])
                if o.get("year") == table["fiscal_year"] and o.get("total") == total
                and o.get("_total_source") == "verified" and o.get("name")]
    if len(officers) != 1:
        return
    officer = officers[0]
    result = dict(end=annual["end"], filed=filed, acc=acc, name=officer["name"],
                  total=int(total), adjusted=int(adjusted))
    metric = " ".join(annual["csm_name"].split())
    if metric and len(metric) <= 80:
        result["metric"] = TRANSLATE.get(metric.lower(), metric)
    keys = ("salary", "bonus", "stock_awards", "option_awards", "non_equity_incentive", "pension_nqdc", "all_other")
    if (all(type(officer.get(k, 0)) in (int, float) for k in keys)
            and sum(officer.get(k, 0) for k in keys) == total
            and ("stock_awards" in officer or "option_awards" in officer)):
        equity = officer.get("stock_awards", 0) + officer.get("option_awards", 0)
        if 0 <= equity <= total:
            result["equity"] = equity
    return result


def run(panel, table, metadata, output):
    proxies_by_id = proxies(metadata)
    summaries = {int(r["cik"]): r for r in json.loads(table.read_text(encoding="utf-8"))["companies"] if r.get("cik")}
    latest = {}
    with panel.open(encoding="utf-8-sig", newline="") as f:
        for row in sorted(csv.DictReader(f), key=lambda item: item["end"]):
            latest[int(row["cik"])] = row
    rows = []
    for cik, row in sorted(latest.items()):
        result = record(row, summaries.get(cik), proxies_by_id.get(cik))
        if result:
            rows.append(f'  "{cik}": ' + json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
    output.write_text("{\n" + ",\n".join(rows) + "\n}\n", encoding="utf-8")
    print(len(rows), "matched proxy statements")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("panel", "table", "metadata", "output"):
        parser.add_argument("--" + k, required=True, type=Path)
    args = parser.parse_args()
    run(args.panel, args.table, args.metadata, args.output)
