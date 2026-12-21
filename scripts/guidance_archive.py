"""Prepare a small, auditable guidance and actual revenue history from public SEC exhibits."""
import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path

import filing_library as library
import management_guidance as guidance

CONFIG = Path(__file__).resolve().parents[1]/"config"


def revenue(rows, kind, ends):
    """One original filing per period. A fourth quarter needs the exact fiscal YTD period."""
    results = {}
    count = Counter(x["end"] for x in rows)
    for r in rows:
        end = r["end"]
        if end not in ends or count[end] != 1:
            continue
        source = [r["filed"], r["acc"]]
        if kind in r:
            value = r[kind][1]
        elif kind == "quarter" and "year" in r:
            tag, annual, start = r["year"]
            ytd = [x for x in rows if "nine" in x and x["nine"][0] == tag and x["nine"][2] == start
                   and x["filed"] < r["filed"] and count[x["end"]] == 1
                   and 75 <= (date.fromisoformat(end)-date.fromisoformat(x["end"])).days <= 105]
            if len(ytd) != 1:
                continue
            value = annual-ytd[0]["nine"][1]
            source.append(ytd[0]["acc"])
        else:
            continue
        if value >= 0:
            results[end] = [value, *source]
    return results


def compile_issuer(t, data, docs, company):
    cik, _ = guidance.ISSUERS[t]
    if data["cik"] != cik or company and company.get("cik") != cik:
        raise ValueError(f"{t} issuer mismatch")
    sets = {"quarter": {}, "year": {}}

    def add(kind, values):
        key = tuple(values[:2])
        if sets[kind].setdefault(key, values) != values:
            raise ValueError(f"{t} ambiguous {kind} outlook on {values[0]}")

    for doc in docs:
        if doc["form"] != "8-K" or doc["cik"] != cik or doc["t"] != t:
            continue
        for kind, values in guidance.extract(t, cik, doc["filed"], doc["url"], doc["text"]):
            add(kind, values)
    for kind, values in guidance.latest(t, company):
        add(kind, values)
    result = {"t": t}
    for kind, records in sets.items():
        if not records:
            continue
        entries = sorted(records.values())
        earnings = revenue(data["rows"], kind, {v[1] for v in entries})
        result[kind] = dict(guides=entries, reported=earnings)
    return result


def build(folder, statements, output):
    companies = statements["companies"]
    results = {}
    for ticker, (cik, _) in guidance.ISSUERS.items():
        path = folder / f"{ticker}.tar.gz"
        if not path.exists():
            path = folder / f"{cik}.tar.gz"
        t, data = library.series(path, cumulative=True)
        if t != ticker:
            raise ValueError(f"{ticker} mismatch")
        result = compile_issuer(t, data, library.exhibits(path), companies.get(t) or {})
        if len(result) == 1:
            raise ValueError(f"{ticker} has no range")
        results[str(cik)] = result
    for kind in ("quarter", "year"):
        print(kind, sum(len(c.get(kind, {}).get("guides", [])) for c in results.values()), "forecasts")
    lines = [f'"{k}":'+json.dumps(v, separators=(",", ":")) for k, v in sorted(results.items())]
    output.write_text("{\n"+",\n".join(lines)+"\n}\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("statements", type=Path)
    parser.add_argument("--output", type=Path, default=CONFIG/"guidance_history.json")
    args = parser.parse_args()
    build(args.folder, json.loads(args.statements.read_text(encoding="utf-8")), args.output)
