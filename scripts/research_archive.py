"""Optional offline import of tabulated SEC numeric statement lines, never live estimates.

The live dashboard only reads the compact accession-checked reference generated here.
A partial match does not count as a filing check or affect the public approval process.
"""
from collections import defaultdict
from datetime import date
import argparse
import json
import re
from pathlib import Path

MIRROR = "w91474575-cloud/Stock-database"
REVISION = "127e4286e050e5630678a744990add4a05c2b488"
INCOME = {
    "revenue": "RevenueFromContractWithCustomerExcludingAssessedTax", "total": "Revenues",
    "op_income": "OperatingIncomeLoss", "gross_profit": "GrossProfit", "net_income": "NetIncomeLoss",
    "shares": "WeightedAverageNumberOfSharesOutstandingBasic",
    "shares_diluted": "WeightedAverageNumberOfDilutedSharesOutstanding",
}
CASH = {
    "ocf": "NetCashProvidedByUsedInOperatingActivities", "capex": "PaymentsToAcquirePropertyPlantAndEquipment",
    "buyback": "PaymentsForRepurchaseOfCommonStock", "sbc": "ShareBasedCompensation",
    "dividends": "PaymentsOfDividendsCommonStock",
}
BALANCE = {
    "total_assets": "Assets", "total_liabilities": "Liabilities", "current_assets": "AssetsCurrent",
    "current_liabilities": "LiabilitiesCurrent", "cash": "CashAndCashEquivalentsAtCarryingValue",
    "receivables": "AccountsReceivableNetCurrent", "inventory": "InventoryNet", "equity": "StockholdersEquity",
    "due": "LongTermDebtCurrent", "long": "LongTermDebtNoncurrent",
    "leaseDue": "LongTermDebtAndFinanceLeaseObligationsCurrent",
    "leaseLong": "LongTermDebtAndFinanceLeaseObligationsNoncurrent",
}
TAGS = {f"us-gaap_{tag}": field for field, tag in {**INCOME, **CASH, **BALANCE}.items()}
ACC = re.compile(r"\d{10}-\d{2}-\d{6}")


def extract(folder, path):
    import duckdb
    db = duckdb.connect(config={"threads": 4, "memory_limit": "2200MB"})
    files = sorted(str(p) for p in folder.glob("*/*.parquet")
                   if re.fullmatch(r"\d+_(?:FY_202[3-7]|q[1-3]_202[4-7])\.parquet", p.name))
    names = ",".join("'" + k + "'" for k in TAGS)
    template = f"""
    SELECT DISTINCT try_cast(cik AS INT) AS cik, form, accession_number AS acc, filing_date AS filed,
           report_date AS ending, statement, fiscal_period AS span, period_end AS stamp,
           concept, try_cast(value AS DOUBLE) AS amount
    FROM read_parquet(?,union_by_name=true)
    WHERE (dimension='False' AND is_breakdown='False' AND abstract='False')
      AND statement IN ('income_statement','balance_sheet','cash_flow')
      AND form IN ('10-K','10-Q') AND concept IN ({names})
      AND isfinite(try_cast(value AS DOUBLE))
    """
    for i in range(0, len(files), 300):
        command = "CREATE TABLE facts AS " if not i else "INSERT INTO facts "
        db.execute(command + template, [files[i:i+300]])
        if i % 3000 == 0:
            print(i, "of", len(files), flush=True)
    db.table("facts").write_parquet(str(path))
    db.close()


def days(end, start):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def load(path, today, wanted):
    """Keep an accession intact. The quarterly and year-to-date amounts never share a key."""
    import duckdb
    con = duckdb.connect()
    lines = con.execute("""SELECT * FROM read_parquet(?)
        WHERE stamp<=ending AND ending<=filed AND filed<=? ORDER BY cik, filed, acc""", [str(path), today])
    records = defaultdict(dict)
    for chunk in iter(lambda: lines.fetchmany(5000), []):
        for cik, form, acc, filed, end, table, span, stamp, tag, n in chunk:
            if (cik not in wanted or not ACC.fullmatch(acc) or not 0 <= days(filed, end) <= 150
                    or not (stamp == end or abs(days(end, stamp) - 365) <= 10)):
                continue
            key = TAGS[tag]
            expected = "cash_flow" if key in CASH else "balance_sheet" if key in BALANCE else "income_statement"
            if expected != table:
                continue
            if key in ("buyback", "dividends", "capex"):
                if n > 0:
                    continue  # The statement must show a cash outflow.
                n = -n
            item = records[cik].setdefault(acc, dict(acc=acc, filed=filed, form=form, end=end, values={}))
            if item["end"] != end or item["form"] != form or item["filed"] != filed:
                raise ValueError(f"conflicting accession {acc}")
            key = (span, stamp != end, key)
            item["values"].setdefault(key, set()).add(int(n) if n == int(n) else n)
    con.close()
    return records


def amounts(entry, span, prior, fields, tag):
    nums = {}
    for k in fields:
        values = entry["values"].get((span, prior, k), set())
        if len(values) == 1:
            nums[k] = next(iter(values))
    if fields == INCOME:
        selected = "total" if tag == "Revenues" else "revenue"
        other = "revenue" if selected == "total" else "total"
        if (selected not in nums or len(entry["values"].get((span, prior, other), set())) > 1
                or (other in nums and nums[selected] != nums[other])):
            return {}
        nums["revenue"] = nums[selected]
        nums.pop("total", None)
    return nums


def fiscal(entry, tag):
    amount = amounts(entry, "FY", False, INCOME, tag)
    if amount.get("revenue", 0) <= 0:
        return None
    return dict(end=entry["end"], acc=entry["acc"], filed=entry["filed"],
                **amount, **amounts(entry, "FY", False, CASH, tag))


def package(row, reports):
    """Match the issuer, accession, end and both years of sales and operating income."""
    q = reports.get(row["acc"])
    if not q or q["form"] != "10-Q" or q["end"] != row["end"] or row.get("scopeConflict"):
        return None
    tag = row["tag"]
    pairs = []
    for span in ("Q1", "Q2", "Q3"):
        new, old = (amounts(q, span, p, INCOME, tag) for p in (False, True))
        if (new.get("revenue") == row["sales"] and old.get("revenue") == row["base"]
                and "op_income" in new and "op_income" in old
                and new["op_income"] == row.get("op") and old["op_income"] == row.get("old")):
            pairs.append((span, new, old))
    if len(pairs) != 1:
        return None
    span, new, old = pairs[0]
    bal = amounts(q, "Q", False, BALANCE, tag)
    if bal.get("total_assets", 0) <= 0:
        return None
    if "equity" in bal and "total_liabilities" in bal:
        # Minority interests can make equity smaller. Large discrepancies deserve manual review.
        if bal["total_liabilities"] + bal["equity"] > bal["total_assets"] * 1.02:
            return None
    duration = "Q1" if span == "Q1" else "YTD"
    ytd = amounts(q, duration, False, CASH, tag)
    year = amounts(q, duration, False, INCOME, tag)
    if not year:
        ytd = {}
    elif "revenue" in year:
        ytd["revenue"] = year["revenue"]
        if "net_income" in year:
            ytd["net_income"] = year["net_income"]
    out = dict(acc=q["acc"], end=q["end"], filed=q["filed"], cik=row["cik"],
               span=span, tag=tag, now=new, old=old, bal=bal, ytd=ytd)
    prior_bal = [item for item in reports.values() if item["form"] == "10-Q"
                 and item["filed"] < q["filed"] and abs(days(q["end"], item["end"]) - 365) <= 10]
    if len(prior_bal) == 1:
        last = prior_bal[0]
        before = amounts(last, "Q", False, BALANCE, tag)
        for k in ("receivables", "inventory"):
            if k in bal and k in before and before[k] > 0:
                old[k] = before[k]
                out["priorBalAcc"] = last["acc"]
    annual = [fiscal(x, tag) for x in reports.values() if x["form"] == "10-K" and x["filed"] <= q["filed"]
              and 60 <= days(q["end"], x["end"]) <= 1120]
    annual = sorted((r for r in annual if r), key=lambda r: r["end"])[-3:]
    if not annual or abs(days(q["end"], annual[-1]["end"]) - int(span[1]) * 91) > 15:
        return out
    if len(annual) == 3 and all(350 <= days(b["end"], a["end"]) <= 380 for a, b in zip(annual, annual[1:])):
        out["years"] = annual
    # Same reporting tag and previous-year aggregate, including the annual figure.
    prior = {**amounts(q, duration, True, CASH, tag), **amounts(q, duration, True, INCOME, tag)}
    base = annual[-1]
    if "revenue" in prior and "revenue" in year:
        trailing = {}
        for k in ("revenue", "op_income", "net_income", "ocf", "capex", "sbc"):
            present = ytd if k in CASH else year
            if k in base and k in prior and k in present:
                trailing[k] = base[k] + present[k] - prior[k]
        for k in ("capex", "sbc"):
            if trailing.get(k, 0) < 0:
                trailing.pop(k)
        if trailing.get("revenue", 0) > 0:
            out.update(ttm=trailing, fy=base["acc"])
    return out


def trends(row, reports):
    """Use the two comparatives in each original filing. Do not bridge gaps or split events.

    The fourth quarter is determined by subtracting the corresponding nine-month
    report from the annual statement in both years. Share counts are averages
    and cannot be subtracted. Preserve both accessions, including for the prior year.
    """
    anchor = reports[row["acc"]]
    tag = row["tag"]
    result = []
    for item in sorted(reports.values(), key=lambda x: x["end"]):
        if item["filed"] > anchor["filed"] or not 0 <= days(anchor["end"], item["end"]) <= 660:
            continue
        record = dict(end=item["end"], filed=item["filed"], acc=item["acc"])
        if item["form"] == "10-K":
            matches = [q for q in reports.values() if q["form"] == "10-Q" and q["filed"] <= item["filed"]
                       and 79 <= days(item["end"], q["end"]) <= 101
                       and amounts(q, "Q3", False, INCOME, tag)]
            if len(matches) != 1:
                continue
            q3 = matches[0]
            record["nineMonths"] = q3["acc"]
            pair = []
            for previous in (False, True):
                year = amounts(item, "FY", previous, INCOME, tag)
                nine = amounts(q3, "YTD", previous, INCOME, tag)
                pair.append({k: year[k] - nine[k] for k in ("revenue", "op_income") if k in year and k in nine})
        elif item["form"] == "10-Q":
            matches = [s for s in ("Q1", "Q2", "Q3") if amounts(item, s, False, INCOME, tag)]
            if len(matches) != 1:
                continue
            pair = [amounts(item, matches[0], p, INCOME, tag) for p in (False, True)]
        else:
            continue
        now, old = pair
        if min(now.get("revenue", 0), old.get("revenue", 0)) <= 0 or "op_income" not in now:
            continue
        record.update(revenue=now["revenue"], prior=old["revenue"], op=now["op_income"])
        if min(now.get("shares", 0), old.get("shares", 0)) > 0:
            record.update(shares=now["shares"], priorShares=old["shares"])
        result.append(record)
    if (len(result) < 2 or len({q["end"] for q in result}) < len(result)
            or result[-1]["acc"] != row["acc"] or result[-1]["revenue"] != row["sales"]
            or result[-1]["op"] != row["op"] or result[-1]["prior"] != row["base"]):
        return []
    return result[-8:]


def run(archive, snapshot, scan, out):
    raw = json.loads(snapshot.read_text(encoding="utf-8"))
    screen = json.loads(scan.read_text(encoding="utf-8"))
    if not raw.get("fetched") or screen.get("fetched") != raw["fetched"]:
        raise ValueError("dates differ")
    # Preserve coverage for controls as well as issuers with a detected change.
    targets = {r["cik"] for r in screen["rows"]}
    focus = {r["cik"] for r in screen["rows"] if r.get("signal") or r.get("growthPass")}
    facts = load(archive, raw["fetched"], targets)
    output = {}
    for r in raw["rows"]:
        cik = r["cik"]
        if cik in targets and r.get("tag") in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"):
            record = package(r, facts.get(cik, {}))
            if record:
                if cik in focus:
                    history = trends(r, facts[cik])
                    if history:
                        record["trend"] = history
                output[cik] = record
    body = [json.dumps(output[k], ensure_ascii=False, allow_nan=False, separators=(",", ":")) for k in sorted(output)]
    out.write_text("[\n" + ",\n".join(body) + "\n]\n", encoding="utf-8")
    print(len(targets), "considered,", len(body), "matched,", sum("years" in r for r in output.values()), "three-year")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=Path, help="optional input to rebuild --ledger")
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--scan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.files:
        extract(args.files, args.ledger)
    run(args.ledger, args.snapshot, args.scan, args.out)
