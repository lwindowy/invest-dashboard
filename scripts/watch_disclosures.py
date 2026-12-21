"""Read comparable balances from verified XBRL statements, including reports outside the scan.

Live facts piggyback on the original SEC request. The optional archive consists
only of numeric observations and accession numbers. Its publication date is
kept distinct from the collector clock. No ticker-specific parsing rules.
"""

import datetime as dt
import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from filing_backup import number, period_gap
from watch_sources import ACC, valid_date

CONFIG = Path(__file__).resolve().parents[1] / "config"
SOURCE = CONFIG / "watch_balances.json"
# Each alternative must be present on the exact same basis at both dates.
# Do not combine a current balance with its long-term counterpart.
GROUPS = (
    ("orders", "미이행 계약액", ("RevenueRemainingPerformanceObligation",)),
    ("deferred", "유동 계약부채", ("ContractWithCustomerLiabilityCurrent", "DeferredRevenueCurrent")),
    ("unbilled", "유동 계약자산", ("ContractWithCustomerAssetNetCurrent",)),
    ("inProgress", "재공품", ("InventoryWorkInProcess",)),
    ("finished", "완제품 재고", ("InventoryFinishedGoods",)),
    ("materials", "원재료 재고", ("InventoryRawMaterials",)),
    ("build", "건설 중인 자산", ("PropertyPlantAndEquipmentConstructionInProgress",)),
    ("invest", "설비투자 약정", ("CapitalExpenditureCommitments",)),
)
TAGS = {tag for _, _, tags in GROUPS for tag in tags}


def domestic(item, stock, picture, today):
    """Comparable Korean quarterly balances from the same statements as revenue."""
    ticker = item["ticker"]
    fund = stock.get("fund") or {}
    if (
        item["market"] != "kr"
        or stock.get("ticker") != ticker
        or picture.get("kind") != "yahoo"
        or picture.get("currency") != "KRW"
        or fund.get("currency") != "KRW"
        or not valid_date(fund.get("fetched"), today, 14)
        or any(picture.get(key) for key in ("aged", "blocked", "waiting", "mismatch"))
    ):
        return {}
    qs = picture.get("quarters") or []
    if not qs or not qs[-1].get("base"):
        return {}
    last = qs[-1]
    inputs = []
    for end in (last["end"], last["base"]):
        rows = [q for q in fund.get("quarters", []) if q.get("date") == end]
        if len(rows) != 1 or not any(q["end"] == end and q["revenue"] == rows[0].get("revenue") for q in qs):
            return {}
        inputs.append(rows[0])
    current, prior = inputs

    def inventory(r):
        keys = ("materials", "inProgress", "finished", "otherStock", "allowance")
        values = {k: number(r[k]) for k in keys if r.get(k) is not None}
        if (
            not values
            or None in values.values()
            or values.get("allowance", 0) > 0
            or any(v < 0 for k, v in values.items() if k != "allowance")
            or sum(values.values()) != number(r.get("inventory"))
        ):
            return set()
        return set(values)

    keys = inventory(current)
    if keys != inventory(prior):
        keys = set()
    rows = []
    for key, label, _ in GROUPS:
        x, y = number(current.get(key)), number(prior.get(key))
        if x is None or y is None or x < 0 or y <= 0:
            continue
        if key == "deferred":
            if any(
                number(r.get("current_liabilities")) is None or r["current_liabilities"] < r[key]
                for r in inputs
            ):
                continue
            label = "유동 이연수익"
        elif key not in keys:
            continue
        rows.append(dict(key=key, label=label, amount=x, prior=y, rate=round((x / y - 1) * 100, 2)))
    if not rows:
        return {}
    return dict(
        end=last["end"],
        base=last["base"],
        issued=fund["fetched"],
        url=f"https://finance.yahoo.com/quote/{ticker}/balance-sheet/",
        rows=rows,
        source="yahoo",
        previous=bool(stock.get("stale") or fund.get("stale")),
    )


def receipt(x, today):
    return (
        valid_date(x.get("filed"), today, 3 * 366)
        and valid_date(x.get("end"), today, 3 * 366)
        and 0 <= period_gap(x["filed"], x["end"]) <= 150
        and x.get("form") in ("10-Q", "10-K")
        and bool(ACC.fullmatch(x.get("acc") or ""))
    )


def match(rows, end, today):
    """A pair requires two distinct original reports and one uniquely identified amount at each end."""
    eligible = [x for x in rows if receipt(x, today)]
    current = [x for x in eligible if x["end"] == end]
    before = [x for x in eligible if 355 <= period_gap(end, x["end"]) <= 375]
    if len(current) != 1 or len(before) != 1:
        return {}
    a, b = current[0], before[0]
    if a["acc"] == b["acc"] or a["filed"] <= b["filed"] or a["form"] != b["form"]:
        return {}
    result = []
    for key, label, tags in GROUPS:

        def value(r):
            present = [(name, number(r["balances"][name])) for name in tags if name in r["balances"]]
            return present[0] if len(present) == 1 else (None, None)

        tag, x = value(a)
        old, y = value(b)
        if not tag or tag != old or x is None or y is None or x < 0 or y <= 0:
            continue
        result.append([tag, x, y])
    if not result:
        return {}
    return dict(
        end=end,
        filed=a["filed"],
        acc=a["acc"],
        form=a["form"],
        base=b["end"],
        priorFiled=b["filed"],
        priorAcc=b["acc"],
        observations=result,
    )


def from_companyfacts(data, cik, quarters, today):
    """Keep only the latest period, not a previous-year comparative filed in its place."""
    if str(data.get("cik", "")).lstrip("0") != str(cik) or not quarters:
        return {}
    end = quarters[-1]["end"]
    if not valid_date(end, today, 210):
        return {}
    gaap = (data.get("facts") or {}).get("us-gaap") or {}
    facts = defaultdict(lambda: defaultdict(set))
    for tag in TAGS:
        for obs in gaap.get(tag, {}).get("units", {}).get("USD", []):
            if obs.get("start") or not valid_date(obs.get("end"), today, 600):
                continue
            r = dict(filed=obs.get("filed"), end=obs["end"], form=obs.get("form"), acc=obs.get("accn"))
            if not receipt(r, today) or (r["end"] != end and not 355 <= period_gap(end, r["end"]) <= 375):
                continue
            facts[r["end"], r["filed"], r["form"], r["acc"]][tag].add(number(obs.get("val")))
    records = []
    for (closing, filed, form, acc), observations in facts.items():
        values = {k: next(iter(v)) if len(v) == 1 else None for k, v in observations.items()}
        records.append(dict(end=closing, filed=filed, form=form, acc=acc, balances=values))
    finding = match(records, end, today)
    return dict(finding, cik=int(cik)) if finding else {}


def build_reference(folder, catalog, output):
    """Reproducible from the same immutable filing library as performance_obligations.json."""
    import csv

    import filing_library

    filing_library.verify_sources(folder, catalog)
    with catalog.open(encoding="utf-8") as f:
        inventory = {x["ticker"]: x for x in csv.DictReader(f)}
    results = {}
    for path in sorted(folder.glob("*.tar.gz")):
        t, issuer = filing_library.series(path, balances=TAGS)
        source = inventory[t]
        if issuer["cik"] != int(source["cik"]) or t in results:
            raise ValueError("catalog issuer mismatch")
        through = dt.date.fromisoformat(source["updated"])
        reports = [r for r in issuer["rows"] if receipt(r, through)]
        for r in reversed(reports):
            if valid_date(r["end"], through, 200) and (entry := match(reports, r["end"], through)):
                results[t] = dict(entry, cik=issuer["cik"])
                break
    lines = [
        json.dumps(k) + ":" + json.dumps(results[k], separators=(",", ":"), allow_nan=False)
        for k in sorted(results)
    ]
    output.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
    print(
        "출처 대조",
        len(inventory),
        "분석 기업",
        len(results),
        "비교 항목",
        sum(len(x["observations"]) for x in results.values()),
    )


@lru_cache(maxsize=1)
def library():
    return json.loads(SOURCE.read_text(encoding="utf-8")) if SOURCE.is_file() else {}


def comparable(item, company, picture, docs, today):
    """Do not promote older, amended or differently scoped filings into the current quarter."""
    cik = item.get("cik")
    if (
        not cik
        or picture.get("currency") != "USD"
        or not picture.get("quarters")
        or picture.get("blocked")
        or picture.get("mismatch")
        or item.get("conflict")
    ):
        return {}
    direct = company.get("operatingFacts") or {}
    candidates = [(direct, False), (library().get(item["ticker"]) or {}, True)]
    for pair, archived in candidates:
        if not pair or pair.get("cik") != cik or not receipt(pair, today):
            continue
        if not archived and company.get("cik") != cik:
            continue
        end, base = pair["end"], pair["base"]
        if not valid_date(end, today, 365) or end > picture["end"] or not valid_date(base, today, 745):
            continue
        if (
            not 355 <= period_gap(end, base) <= 375
            or not valid_date(pair["priorFiled"], today, 745)
            or not 0 <= period_gap(pair["priorFiled"], base) <= 150
            or not ACC.fullmatch(pair["priorAcc"])
            or pair["priorAcc"] == pair["acc"]
        ):
            continue
        if any(
            d.get("end") in (end, base)
            and d["form"].removesuffix("/A") in ("10-Q", "10-K")
            and (
                d["acc"] != (pair["acc"] if d["end"] == end else pair["priorAcc"]) or d["form"] != pair["form"]
            )
            for d in docs
        ):
            continue
        document = picture.get("document") or {}
        if end == picture["end"] and document.get("acc") and document["acc"] != pair["acc"]:
            continue
        amounts = {}
        for tag, x, y in pair["observations"]:
            if tag not in TAGS or number(x) is None or number(y) is None or x < 0 or y <= 0 or tag in amounts:
                return {}
            amounts[tag] = (x, y)
        rows = []
        for key, label, tags in GROUPS:
            found = [t for t in tags if t in amounts]
            if len(found) != 1:
                continue
            tag = found[0]
            x, y = amounts[tag]
            rows.append(
                dict(key=key, label=label, tag=tag, amount=x, prior=y, rate=round((x / y - 1) * 100, 2))
            )
        if rows:

            def page(acc):
                return f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.html"

            return dict(
                end=end,
                base=base,
                issued=pair["filed"],
                url=page(pair["acc"]),
                priorUrl=page(pair["priorAcc"]),
                rows=rows,
                archive=archived,
                previous=bool(
                    end != picture["end"]
                    or picture.get("newer")
                    or picture.get("aged")
                    or picture.get("waiting")
                    or not valid_date(end, today, 150)
                ),
            )
    return {}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--catalog", type=Path, default=CONFIG.parent / "docs/filing-sources.csv")
    parser.add_argument("--output", type=Path, default=SOURCE)
    args = parser.parse_args()
    build_reference(args.folder, args.catalog, args.output)
