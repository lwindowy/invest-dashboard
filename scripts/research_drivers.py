"""Offline extraction of reconciled, paired product or segment revenue from the statement archive.

One XBRL axis at a time. A named residual is used only for VCEL. No geographical, customer or arbitrary
combinations of members. Do not fill absent comparatives with zero.
"""
import argparse
from collections import defaultdict
from datetime import date
import json
import math
from pathlib import Path
import re

from research_archive import INCOME
import statement_scope

AXES = {
    "srt:ProductOrServiceAxis": "제품·서비스",
    "us-gaap:StatementBusinessSegmentsAxis": "사업부",
    "us-gaap:ResearchAndDevelopmentArrangementContractToPerformForOthersByTypeAxis": "연구개발 계약별 제품",
}


def valid(lines, now, before):
    """Exact agreement for both periods, including the signs. No partial sums."""
    if not 2 <= len(lines) <= 12 or not (now > 0 and before > 0):
        return False
    if any(not isinstance(label, str) or not 0 < len(label.strip()) <= 120
           or not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in (a, b))
           for label, a, b in lines):
        return False
    return (len({label.strip().casefold() for label, _, _ in lines}) == len(lines)
            and sum(a for _, a, _ in lines) == now and sum(b for _, _, b in lines) == before
            and sum(a > 0 for _, a, _ in lines) >= 2)


def cloud(facts, row):
    """IREN's 2026-09-30 10-Q shows AI services and leases within the AI subtotal."""
    if row["tag"] != statement_scope.TOTAL or row["end"] != "2026-09-30":
        return None
    data = defaultdict(set)
    for tag, period, stamp, axis, _, label, amount in facts:
        if (period == "Q1" and stamp in ("2026-09-30", "2025-09-30")
                and axis in (None, "srt:ProductOrServiceAxis")):
            data[tag, label if axis else None, stamp].add(amount)
    ai = statement_scope.AI
    labels = [(statement_scope.TOTAL, None), (ai, None), (ai, "AI Cloud Services"),
              (ai, "AI Cloud Lease"), ("RevenueNotFromContractWithCustomer", None)]
    by_year = []
    for stamp, sales in (("2026-09-30", row["sales"]), ("2025-09-30", row["base"])):
        values = [data[tag, label, stamp] for tag, label in labels]
        if not all(len(v) == 1 for v in values):
            return None
        total, subtotal, service, lease, mining = (next(iter(v)) for v in values)
        if subtotal != service + lease or total != subtotal + mining or total != sales:
            return None
        by_year.append((service, lease, mining))
    parts = [list(x) for x in zip(("AI 클라우드 서비스", "AI 클라우드 리스", "비트코인 채굴"), *by_year)]
    if valid(parts, row["sales"], row["base"]):
        return dict(axis="IREN:CloudAndMining", lines=parts)


# Explicit, filing-specific component trees. Do not find subsets by fitting totals.
ANIP = (1023024, "0001023024-26-000078")
VCEL = (887359, "0001628280-26-070657")
UNALLOCATED = "그 외 매출 합계 (차감 계산)"


def reviewed_products(members, key):
    """Deduplicate overlapping subtotals in two reviewed 2026 Q3 disclosures."""
    lines = {k: [label, next(iter(x[False])), next(iter(x[True]))] for (k, label), x in members.items()}
    if key == ANIP:
        gel, eye = "anip_SalesOfCortrophinGelMember", "anip_SalesOfILUVIENAndYUTIQMember"
        brand = "anip_SalesOfEstablishedBrandsMember"
        fees = "anip_SalesOfEstablishedBrandRoyaltiesAndOtherRevenuesMember"
        generic, other = "anip_SalesOfGenericPharmaceuticalProductsMember", "anip_SalesOfGenericOtherRevenuesMember"
        rare = "anip_TotalSalesOfRareDiseasePharmaceuticalProductsMember"
        checks = {rare: (gel, eye), "anip_TotalSalesOfRareDiseaseAndBrandsMember": (rare, brand, fees),
                  "anip_TotalSalesOfGenericsAndOtherMember": (generic, other)}
        parts = [gel, eye, brand, fees, generic, other]
        # The regulatory-status breakdown intersects these groups.
        if set(lines) != {*checks, *parts, "anip_UnapprovedProductsMember"}:
            return []
        for parent, children in checks.items():
            if any(lines[parent][i] != sum(lines[k][i] for k in children) for i in (1, 2)):
                return []
        return [lines[k] for k in parts]
    if key == VCEL:
        total, epicel = "vcel_MACIImplantsAndKitsMember", "vcel_EpicelMember"
        if set(lines) == {total, epicel}:
            return [lines[total], lines[epicel]]
    return []


def reconcile(facts, row):
    """Prefer the more detailed of complete breakdowns, never the fastest growth."""
    if row.get("scopeConflict") or row["tag"] not in (INCOME["revenue"], INCOME["total"]):
        return None
    if row.get("cik") == statement_scope.IREN and row.get("acc") == statement_scope.Q1:
        return cloud(facts, row)
    total = defaultdict(set)
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    for tag, span, stamp, axis, member, label, amount in facts:
        if tag not in (INCOME["revenue"], INCOME["total"]):
            continue
        lag = (date.fromisoformat(row["end"]) - date.fromisoformat(stamp)).days
        if lag and abs(lag-365) > 10:
            continue
        if not axis:
            total[span, tag, bool(lag)].add(amount)
        elif axis in AXES and tag == row["tag"]:
            groups[span, axis][member, label][bool(lag)].add(amount)
    options = []
    for (span, axis), members in groups.items():
        if not all(total.get((span, row["tag"], old)) == {value}
                   and all(v == {value} for (s, _, earlier), v in total.items() if span == s and earlier == old)
                   for old, value in [(False, row["sales"]), (True, row["base"])]):
            continue
        key = row.get("cik"), row.get("acc")
        reviewed = (key in (ANIP, VCEL) and row["end"] == "2026-09-30" and span == "Q3"
                    and row["tag"] == INCOME["revenue"] and axis == "srt:ProductOrServiceAxis")
        if reviewed and key == VCEL:
            # Only the published MACI total is usable. Repeated subcomponents
            # have conflicting amounts across payment channels. Never sum them.
            members = {k: v for k, v in members.items()
                       if k[0] not in ("vcel_ImplantsMember", "vcel_BiopsyKitsMember")}
        if (any(not key or not label or len(x[True]) != 1 or len(x[False]) != 1
                for (key, label), x in members.items()) or len({k for k, _ in members}) != len(members)):
            continue
        parts = [[label, next(iter(x[False])), next(iter(x[True]))] for (_, label), x in members.items()]
        if reviewed:
            parts = reviewed_products(members, key)
            if key == VCEL and parts:
                parts.append([UNALLOCATED, row["sales"] - sum(line[1] for line in parts),
                              row["base"] - sum(line[2] for line in parts)])
        if valid(parts, row["sales"], row["base"]):
            options.append((span, axis, sorted(parts, key=lambda v: (-v[1], v[0]))))
    if not options or len({s for s, _, _ in options}) != 1:
        return None
    _, axis, parts = min(options, key=lambda x: (-len(x[2]), list(AXES).index(x[1])))
    return dict(axis=axis, lines=parts)


def read_rows(files):
    import duckdb
    db = duckdb.connect(config={"threads": 4, "memory_limit": "1600MB"})
    for offset in range(0, len(files), 300):
        result = db.execute("""
        SELECT DISTINCT try_cast(cik AS INT), accession_number, report_date, filing_date,
                replace(concept,'us-gaap_',''), fiscal_period, period_end,
                CASE WHEN dimension='True' THEN dimension_axis END,
                dimension_member, dimension_member_label, try_cast(value AS DOUBLE)
        FROM read_parquet(?,union_by_name=true)
        WHERE form='10-Q' AND statement='income_statement' AND abstract='False'
          AND concept IN ('us-gaap_RevenueFromContractWithCustomerExcludingAssessedTax','us-gaap_Revenues',
                          'us-gaap_RevenueNotFromContractWithCustomer')
          AND fiscal_period IN ('Q1','Q2','Q3') AND isfinite(try_cast(value AS DOUBLE))
          AND ((dimension='False' AND is_breakdown='False') OR (dimension='True' AND dimension_axis IS NOT NULL))
        """, [files[offset:offset+300]])
        yield from result.fetchall()
    db.close()


def run(folder, snapshot, filings, out):
    def read(p):
        return json.loads(p.read_text(encoding="utf-8"))
    records = read(snapshot)["rows"]
    receipts = {x["cik"]: x for x in read(filings)["rows"]}
    targets = {(r["cik"], r["acc"], r["end"], receipts[r["cik"]]["filed"]): r for r in records
               if r["cik"] in receipts and r["acc"] == receipts[r["cik"]]["acc"]}
    files = sorted(str(p) for p in folder.glob("*/*.parquet")
                   if re.fullmatch(r"\d+_q[1-3]_202[6-7]\.parquet", p.name))
    source = defaultdict(list)
    for cik, acc, end, filed, *fields in read_rows(files):
        k = (cik, acc, end, filed)
        if k in targets:
            if fields[-1].is_integer():
                fields[-1] = int(fields[-1])
            source[k].append(fields)
    results = []
    for key, values in sorted(source.items()):
        if data := reconcile(values, targets[key]):
            cik, acc, end, filed = key
            results.append(dict(cik=cik, acc=acc, end=end, filed=filed, tag=targets[key]["tag"], **data))
    body = [json.dumps(r, separators=(",", ":"), allow_nan=False, ensure_ascii=False) for r in results]
    out.write_text("[\n" + ",\n".join(body) + "\n]\n", encoding="utf-8")
    print(len(results), "with paired product or segment revenue")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("files", "snapshot", "filings", "out"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    run(args.files, args.snapshot, args.filings, args.out)
