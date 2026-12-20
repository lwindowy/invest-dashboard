"""Optional referenced Form 4 examples, kept separate from directly collected SEC documents.

A public, dated secondary index supplies prompts for manual review only.
Do not infer a net flow, an absence of trades or discretionary intent.
"""
import argparse
from collections import defaultdict
from datetime import date, datetime
import json
import math
from pathlib import Path
import re

SOURCE = "michaelgonzalezv/edgar-form4-live@e4172880f249696e1480e650a8e975e32da0b6d0"
CUTOFF = date(2026, 12, 18)
EQUITY = re.compile(r"(?:Class [A-Z] )?(?:common stock|common shares|ordinary shares)", re.I)
ACC = re.compile(r"\d{10}-\d{2}-\d{6}")


def positive(x):
    return type(x) in (float, int) and math.isfinite(x) and x > 0


def current(stamp):
    try:
        return 0 <= (CUTOFF - date.fromisoformat(stamp)).days <= 90
    except (ValueError, TypeError):
        return False


def select(records):
    """One original, single-owner filing. Retain like trades on the same day together."""
    first = records[0]
    filed = first.get("filing_date")
    if (not filed or not ACC.fullmatch(first.get("accession_no") or "")
            or not current(filed)):
        return []
    if (not first.get("owner_names") or ";" in first["owner_names"]
            or not (first.get("is_director") is True or first.get("is_officer") is True)):
        return []
    common = ("ticker", "cik", "accession_no", "filing_date", "owner_names", "is_director", "is_officer")
    groups, seen = defaultdict(list), set()
    other = False
    for x in records:
        if (x.get("form_type") != "4" or any(x.get(k) != first.get(k) for k in common)
                or not x.get("aceptado_en") or datetime.fromisoformat(x["aceptado_en"]).date() > CUTOFF):
            return []
        if x.get("code") not in ("P", "S"):
            other = True
            continue
        buy = x["code"] == "P"
        if (x.get("direct_indirect") != "D" or x.get("equity_swap") is not False
                or not EQUITY.fullmatch(x.get("security") or "")
                or x.get("acquired_disposed") != ("A" if buy else "D")
                or not positive(x.get("price")) or not positive(x.get("shares"))
                or x.get("signed_shares") != (1 if buy else -1) * x["shares"]):
            continue
        stamp = x.get("transaction_date")
        if not current(stamp) or stamp > filed:
            continue
        label = (stamp, x["code"], x["security"], x["shares"], x["price"], x.get("shares_remaining"))
        if label in seen:
            return []  # A repeated line could be an amended, joint or duplicate filing.
        seen.add(label)
        groups[stamp, x["code"], x["security"]].append(x)
    results = []
    for (stamp, code, security), rows in groups.items():
        amount = sum(r["price"] * r["shares"] for r in rows)
        if not positive(amount):
            continue
        mention = any("10b5" in (r.get("footnote_text") or "").lower() for r in rows)
        role = "임원·이사" if first["is_officer"] and first["is_director"] else "임원" if first["is_officer"] else "이사"
        results.append(dict(acc=first["accession_no"], filed=filed, date=stamp, role=role, code=code,
                            shares=sum(r["shares"] for r in rows), value=round(amount, 2), lines=len(rows),
                            mentionsPlan=mention, mixed=other))
    return results


def run(folder, snapshot, filings, output):
    def read(p):
        return json.loads(p.read_text(encoding="utf-8"))
    anchors = {(r["cik"], r["acc"]) for r in read(filings)["rows"] if r["filed"] <= str(CUTOFF)}
    targets = {r["cik"]: r for r in read(snapshot)["rows"] if (r["cik"], r["acc"]) in anchors}
    blocked, groups = set(), defaultdict(list)
    for p in sorted(folder.glob("2026*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            doc = json.loads(line)
            cik = doc["cik"]
            if cik not in targets:
                continue
            if doc["form_type"] == "4/A":
                blocked.add(cik)
            groups[doc["accession_no"]].append(doc)
    companies = defaultdict(list)
    for records in groups.values():
        first = records[0]
        cik = first["cik"]
        if cik not in blocked and targets[cik]["t"] == first["ticker"]:
            companies[cik].extend(select(records))
    results = []
    for cik, trades in sorted(companies.items()):
        trades.sort(key=lambda r: (r["filed"], r["date"], r["acc"]), reverse=True)
        # Display dated examples, never a sum of just the selected filings.
        examples = [r for code in ("P", "S") for r in [x for x in trades if x["code"] == code][:2]]
        if examples:
            results.append(dict(cik=cik, t=targets[cik]["t"], acc=targets[cik]["acc"], examples=examples))
    lines = [json.dumps(r, separators=(",", ":"), ensure_ascii=False, allow_nan=False) for r in results]
    output.write_text('{"asof":"' + str(CUTOFF) + '","rows":[\n' + ",\n".join(lines) + "\n]}\n", encoding="utf-8")
    print(len(lines), "issuers with dated examples,", sum(len(r["examples"]) for r in results), "examples")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("folder", "snapshot", "filings", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    run(args.folder, args.snapshot, args.filings, args.output)
