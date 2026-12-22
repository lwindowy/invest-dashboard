"""Supplement, never overwrite, the original revenue reconciliation.

Only the optional offline importer uses duckdb. An identified XBRL member
and identical accession, dates, basis, and two full quarter totals are
required. No search for subsets whose amounts happen to match.
"""

import argparse
import json
import re
from collections import defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path

from market_basis import change, divide
from research_archive import INCOME, REVISION
from research_drivers import AXES, valid
from review_prices import positive, recent

OPERATING = "srt:ConsolidationItemsAxis"
PRODUCT = "srt:ProductOrServiceAxis"
FILE = Path(__file__).resolve().parents[1] / "config/business_products.json"
# Each reviewed view fixes the level at which overlapping product trees
# are read. Other accessions may have changed the entire hierarchy.
VIEWS = {
    (1045810, "0001045810-26-000101"): (
        "시장별 매출",
        {"nvda_DataCenterMember": "데이터센터", "nvda_EdgeComputingMember": "엣지 컴퓨팅"},
        {"nvda_DataCenterMember": ["nvda_HyperscaleMember", "nvda_AICloudsIndustrialEnterpriseMember"]},
    ),
    (1318605, "0001628280-26-066775"): (
        "사업별 매출",
        {
            "tsla_AutomotiveRevenuesMember": "자동차",
            "tsla_EnergyGenerationAndStorageMember": "발전·저장",
            "tsla_ServicesAndOtherMember": "서비스 등",
        },
        {
            "tsla_AutomotiveRevenuesMember": [
                "tsla_AutomotiveSalesMember",
                "tsla_AutomotiveLeasingMember",
                "tsla_AutomotiveRegulatoryCreditsMember",
            ],
            "tsla_EnergyGenerationAndStorageMember": [
                "tsla_EnergyGenerationAndStorageSalesMember",
                "tsla_EnergyGenerationAndStorageLeasingMember",
            ],
        },
    ),
    (1018724, "0001018724-26-000040"): (
        "제품·서비스별 매출",
        {
            "amzn_OnlineStoresMember": "온라인 매장",
            "amzn_PhysicalStoresMember": "오프라인 매장",
            "amzn_ThirdPartySellerServicesMember": "판매자 서비스",
            "amzn_AdvertisingServicesMember": "광고",
            "amzn_SubscriptionServicesMember": "구독",
            "amzn_AmazonWebServicesMember": "AWS",
            "amzn_OtherServicesMember": "기타",
        },
        {},
    ),
    (872589, "0000872589-26-000034"): (
        "유형별 매출",
        {
            "regn_CollaborationRevenueMember": "협력사 매출",
            "us-gaap_ProductMember": "제품 순매출",
            "us-gaap_ProductAndServiceOtherMember": "기타 매출",
        },
        {},
    ),
}


def extract(row, data):
    key = row["cik"], row["acc"]
    span = {s for s, *_ in data}
    dates = sorted({d for _, d, *_ in data})
    if (
        len(span) != 1
        or len(dates) != 2
        or dates[1] != row["end"]
        or not 355 <= (date.fromisoformat(dates[1]) - date.fromisoformat(dates[0])).days <= 375
    ):
        return
    totals, values = defaultdict(set), defaultdict(set)
    axis = PRODUCT if key in VIEWS else OPERATING
    for _, end, dim, member, label, value in data:
        if not dim:
            totals[end].add(value)
        elif dim == axis:
            if axis == OPERATING:
                if member != "us-gaap_OperatingSegmentsMember":
                    continue
                if label == "Operating Segments":
                    if value != row["quarter" if end == dates[1] else "base"]:
                        return
                    continue
                if not isinstance(label, str) or not label.startswith("Operating Segments - "):
                    return
                member = label.removeprefix("Operating Segments - ").strip()
            values[end, member].add(value)
    if totals[dates[1]] != {row["quarter"]} or totals[dates[0]] != {row["base"]}:
        return
    labels = sorted({k for _, k in values})
    title, names, checks = VIEWS.get(key, ("영업 부문별 매출", {k: k for k in labels}, {}))
    required = set(names) | {k for children in checks.values() for k in children}
    if any(len(values[end, k]) != 1 for end in dates for k in required):
        return

    def get(end, member):
        return next(iter(values[end, member]))

    if any(
        get(end, parent) != sum(get(end, child) for child in children)
        for parent, children in checks.items()
        for end in dates
    ):
        return
    parts = [[label, get(dates[1], k), get(dates[0], k)] for k, label in names.items()]
    if valid(parts, row["quarter"], row["base"]):
        return dict(
            cik=row["cik"],
            acc=row["acc"],
            filed=row["filed"],
            end=row["end"],
            prior=dates[0],
            axis=title,
            lines=sorted(parts, key=lambda x: (-x[1], x[0])),
        )


def import_archive(files, market, output):
    import duckdb

    db = duckdb.connect(config={"threads": 4, "memory_limit": "1200MB"})
    rows = json.loads(market.read_bytes())["rows"]
    lookup = {
        (r["cik"], r["acc"], r["end"], r["filed"]): r
        for r in rows.values()
        if r["family"] == "business"
        and not r.get("partial")
        and not r.get("discrepancy")
        and positive(r.get("quarter"))
        and positive(r.get("base"))
        and ((r["cik"], r["acc"]) in VIEWS or not r.get("evidence", {}).get("division"))
    }
    targets = {str(k[0]) for k in lookup}
    paths = sorted(
        str(p)
        for p in files.glob("*/*.parquet")
        if p.parent.name in targets and re.fullmatch(r"\d+_q[1-3]_\d{4}\.parquet", p.name)
    )
    data = defaultdict(list)
    for i in range(0, len(paths), 250):
        points = db.execute(
            """
            SELECT DISTINCT try_cast(cik AS INT), accession_number, report_date, filing_date,
              replace(concept,'us-gaap_',''), fiscal_period, period_end,
              CASE WHEN dimension='True' THEN dimension_axis END,
              dimension_member, label, try_cast(value AS DOUBLE)
            FROM read_parquet(?, union_by_name=true)
            WHERE form='10-Q' AND statement='income_statement' AND abstract='False'
              AND concept IN ('us-gaap_RevenueFromContractWithCustomerExcludingAssessedTax','us-gaap_Revenues')
              AND fiscal_period IN ('Q1','Q2','Q3') AND isfinite(try_cast(value AS DOUBLE))
              AND ((dimension='False' AND is_breakdown='False') OR (dimension='True' AND dimension_axis IN
                     ('srt:ProductOrServiceAxis','srt:ConsolidationItemsAxis')))
        """,
            [paths[i : i + 250]],
        ).fetchall()
        for cik, acc, end, filed, tag, *obs in points:
            key = cik, acc, end, filed
            if key in lookup and tag in (INCOME["total"], INCOME["revenue"]):
                obs[-1] = int(obs[-1]) if obs[-1].is_integer() else obs[-1]
                data[key, tag].append(obs)
    db.close()
    confirmed = {}
    for (key, tag), dataset in sorted(data.items()):
        item = extract(lookup[key], dataset)
        if item:
            if item["cik"] in confirmed:
                raise ValueError("conflicting revenue tags")
            confirmed[item["cik"]] = dict(tag=tag, **item)
    if not confirmed:
        raise ValueError("no matched filings")
    body = [
        json.dumps(x, separators=(",", ":"), allow_nan=False, ensure_ascii=False) for x in confirmed.values()
    ]
    output.write_text("[\n" + ",\n".join(body) + "\n]\n", encoding="utf-8")
    print(REVISION, len(body), "additional segment checks")


@lru_cache(maxsize=1)
def products():
    original = json.loads(FILE.with_name("revenue_drivers.json").read_bytes())
    axes = {**AXES, "IREN:CloudAndMining": "AI 클라우드와 채굴"}
    by_issuer = {x["cik"]: dict(x, axis=axes[x["axis"]]) for x in original}
    for x in json.loads(FILE.read_bytes()):
        by_issuer[x["cik"]] = x
    return by_issuer


def evidence(r, day):
    if (
        r["family"] != "business"
        or r.get("partial")
        or r.get("discrepancy")
        or not positive(r.get("quarter"))
        or not positive(r.get("base"))
        or not recent(r.get("end"), day, 150)
        or not recent(r.get("filed"), day, 150)
    ):
        return
    source = products().get(r["cik"])
    if (
        not source
        or any(r.get(k) != source[k] for k in ("acc", "end", "filed"))
        or not valid(source["lines"], r["quarter"], r["base"])
    ):
        return
    # The archive supplies the label of a different measure for these
    # members. The XBRL concept is revenue, not unfulfilled obligations.
    # Bind display names to this one accession and keep the product sums.
    labels = {}
    if (r["cik"], r["acc"]) == (874238, "0000874238-26-000125"):
        labels = {
            "E-Infrastructure Solutions RPOs": "전자 인프라",
            "Transportation Solutions RPOs": "교통 인프라",
            "Building Solutions RPOs - Commercial": "건축",
        }
    return dict(
        axis=source["axis"],
        lines=[
            dict(
                name=labels.get(label, label),
                weight=divide(now, r["quarter"]),
                growth=change(now, old),
                points=divide(now - old, r["base"]),
            )
            for label, now, old in source["lines"]
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("files", "market", "output"):
        parser.add_argument(arg, type=Path)
    import_archive(**vars(parser.parse_args()))
