"""Reproduce outstanding share changes from the statement of stockholders' equity.

The archive supplies signed presentation values. Never take absolute values,
fit a sign to the residual, turn an unknown movement into zero or equate an
option grant with actual share issuance. See docs/research-method.md.
"""
import argparse
from collections import defaultdict
from datetime import date
import json
import math
from pathlib import Path
import re

import statement_scope

BALANCES = {"CommonStockSharesOutstanding", "SharesOutstanding"}
LABELS = {
    "issue": "신주 발행", "atm": "시장가 증자", "mna": "인수 대가", "convert": "전환·교환",
    "award": "주식보상·임직원 제도", "restricted": "제한 주식·유닛", "option": "옵션 등 행사",
    "employee": "임직원 주식 매입", "tax": "세금 원천징수", "cancel": "보상 취소·실효",
    "buyback": "주식 매입·소각",
}
NEGATIVE = {"tax", "cancel", "buyback"}
CODES = {
    "StockIssuedDuringPeriodSharesNewIssues": "issue",
    "StockIssuedDuringPeriodSharesAcquisitions": "mna",
    "StockIssuedDuringPeriodSharesConversionOfConvertibleSecurities": "convert",
    "StockIssuedDuringPeriodSharesConversionOfUnits": "convert",
    "StockIssuedDuringPeriodSharesStockOptionsExercised": "option",
    "StockIssuedDuringPeriodSharesEmployeeStockPurchasePlans": "employee",
    "StockIssuedDuringPeriodSharesEmployeeBenefitPlan": "award",
    "StockIssuedDuringPeriodSharesShareBasedCompensation": "award",
    "StockIssuedDuringPeriodSharesShareBasedCompensationGross": "award",
    "StockIssuedDuringPeriodSharesRestrictedStockAwardNetOfForfeitures": "restricted",
    "StockIssuedDuringPeriodSharesRestrictedStockAwardGross": "restricted",
    "RestrictedStockSharesIssuedNetOfSharesForTaxWithholdings": "restricted",
    "StockIssuedDuringPeriodSharesRestrictedStockAwardForfeited": "cancel",
    "StockIssuedDuringPeriodSharesShareBasedCompensationForfeited": "cancel",
    "StockRepurchasedAndRetiredDuringPeriodShares": "buyback",
    "StockRepurchasedDuringPeriodShares": "buyback",
    "SharesPaidForTaxWithholdingForShareBasedCompensation": "tax",
}
OPTIONS = "ShareBasedCompensationArrangementByShareBasedPaymentAwardOptionsGrantsInPeriod"
RECEIPT = re.compile(r"\d{10}-\d{2}-\d{6}")


def valid(start, end, moves):
    """Require integer shares, signed flows and an exactly reconciled roll-forward."""
    return (type(start) is int and type(end) is int and min(start, end) > 0
            and isinstance(moves, dict) and 1 <= len(moves) <= len(LABELS)
            and all(key in LABELS and type(x) is int and x != 0 and (x < 0) == (key in NEGATIVE)
                    for key, x in moves.items()) and start + sum(moves.values()) == end)


def balance(lines, which):
    found = [(tag, n) for tag, label, n in lines if tag in BALANCES and which in label.lower()]
    if len(found) == 1 and found[0][1] > 0:
        return found[0]


def reconcile(row, lines, previous):
    first, last = balance(lines, "beginning"), balance(lines, "ending")
    if not first or not last or first[0] != last[0] or first != previous:
        return
    changes = defaultdict(int)
    seen = set()
    for tag, label, n in lines:
        if tag in BALANCES or not n:
            continue
        key = CODES.get(tag)
        if (tag == OPTIONS and row["cik"] == statement_scope.IREN and row["acc"] == statement_scope.Q1
                and label == "Issuance of Ordinary shares – stock options (in shares)" and n == 453431):
            key = "option"
        if not key:
            if "Shares" in tag or re.search(r"\(in shares\)|,\s*shares$", label, re.I):
                return
            continue
        if (key in NEGATIVE) != (n < 0) or tag in seen:
            return
        seen.add(tag)
        if key == "issue" and re.search(r"\bat[- ]the[- ]market\b", label, re.I):
            key = "atm"
        changes[key] += n
    moves = {k: changes[k] for k in LABELS if changes[k]}
    if valid(first[1], last[1], moves):
        return dict(start=first[1], endShares=last[1], moves=moves)


def read_rows(folder):
    import duckdb
    files = sorted(str(p) for p in folder.glob("*/*.parquet")
                   if re.fullmatch(r"\d+_(FY|q[1-3])_202[67]\.parquet", p.name))
    with duckdb.connect(config={"threads": 4, "memory_limit": "1600MB"}) as db:
        for offset in range(0, len(files), 300):
            data = db.execute("""
            SELECT DISTINCT try_cast(cik AS INT), accession_number, report_date, filing_date, form,
                   replace(concept,'us-gaap_',''), label, try_cast(value AS DOUBLE)
            FROM read_parquet(?,union_by_name=true)
            WHERE form IN ('10-Q','10-K') AND statement='statement_of_equity' AND abstract='False'
              AND dimension='False' AND is_breakdown='False' AND report_date=period_end
              AND report_date>='2026-01-01'
              AND ((form='10-Q' AND fiscal_period IN ('Q1','Q2','Q3')) OR (form='10-K' AND fiscal_period='FY'))
            """, [files[offset:offset+300]]).fetchall()
            yield from data


def run(files, snapshot, filings, out):
    receipts = {x["cik"]: x for x in json.loads(filings.read_text(encoding="utf-8"))["rows"]}
    targets = {x["cik"]: x for x in json.loads(snapshot.read_text(encoding="utf-8"))["rows"]
               if receipts.get(x["cik"], {}).get("acc") == x["acc"]}
    source = defaultdict(lambda: defaultdict(set))
    invalid = set()
    for cik, acc, end, filed, form, tag, label, n in read_rows(files):
        if (cik not in targets or not RECEIPT.fullmatch(acc) or not end <= filed <= receipts[cik]["filed"]
                or end > targets[cik]["end"]):
            continue
        if not tag or not label or n is None or not math.isfinite(n) or not n.is_integer():
            if tag in BALANCES or tag in CODES or "shares" in (label or "").lower():
                invalid.add(acc)
            continue
        source[cik][end, acc, filed, form].add((tag, label, int(n)))
    results = []
    for cik in sorted(source):
        r = targets[cik]
        end, acc, filed = r["end"], r["acc"], receipts[cik]["filed"]
        lines = source[cik].get((end, acc, filed, "10-Q"))
        prior = [(e, a, f, balance(v, "ending")) for (e, a, f, _), v in source[cik].items()
                 if 75 <= (date.fromisoformat(end) - date.fromisoformat(e)).days <= 105]
        if not lines or len(prior) != 1 or acc in invalid or prior[0][1] in invalid:
            continue
        date0, acc0, filed0, opening = prior[0]
        if moves := reconcile(r, lines, opening):
            results.append(dict(cik=cik, acc=acc, end=end, filed=filed, prevEnd=date0,
                                prevAcc=acc0, prevFiled=filed0, **moves))
    body = [json.dumps(r, separators=(",", ":"), allow_nan=False) for r in results]
    out.write_text("[\n" + ",\n".join(body) + "\n]\n", encoding="utf-8")
    print(len(results), "filings with reconciled share movements")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("files", "snapshot", "filings", "out"):
        parser.add_argument("--" + key, required=True, type=Path)
    run(**vars(parser.parse_args()))
