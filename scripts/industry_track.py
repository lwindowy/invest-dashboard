"""Trailing operating history. No personal data or projection of historical returns."""
import datetime as dt
from collections import defaultdict

from capital_metrics import OCF, CAPEX
from review_prices import finite, positive, recent


def annuals(gaap, revenue_tag, today):
    """Read one filed version per annual period, rejecting ambiguous facts or mixed periods."""
    tags = {"revenue": revenue_tag, "op_income": "OperatingIncomeLoss", "net_income": "NetIncomeLoss",
            "ocf": OCF, "capex": CAPEX, "buyback": "PaymentsForRepurchaseOfCommonStock",
            "sbc": "ShareBasedCompensation"}
    records = defaultdict(lambda: defaultdict(set))
    for key, tag in tags.items():
        for x in gaap.get(tag, {}).get("units", {}).get("USD", []):
            if (x.get("form") not in ("10-K", "10-K/A") or not finite(x.get("val"))
                    or not recent(x.get("filed"), today, 5 * 366)):
                continue
            try:
                start, end, filed = (dt.date.fromisoformat(x[k]) for k in ("start", "end", "filed"))
                if 354 <= (end - start).days <= 375 and end <= filed and x.get("accn"):
                    records[end, start, filed, x["accn"]][key].add(x["val"])
            except (ValueError, KeyError, TypeError):
                continue
    latest = {}
    for (end, start, filed, acc), fields in sorted(records.items()):
        if "revenue" not in fields:
            continue
        latest[end] = dict(start=str(start), end=str(end), filed=str(filed), acc=acc,
                           **{key: next(iter(values)) for key, values in fields.items() if len(values) == 1})
    return list(latest.values())[-3:]


def evaluate(rows, today):
    """Require three consecutive full fiscal years. Aggregate cash conversion only on positive total income."""
    if len(rows) < 3:
        return {}
    years = []
    for row in rows[-3:]:
        if not positive(row.get("revenue")):
            return {}
        try:
            start, end = (dt.date.fromisoformat(row[k]) for k in ("start", "end"))
        except (ValueError, KeyError, TypeError):
            return {}
        if not 354 <= (end - start).days <= 375 or end > today:
            return {}
        if years and (start - dt.date.fromisoformat(years[-1]["end"])).days != 1:
            return {}
        years.append(row)
    if not recent(years[-1]["end"], today, 495):
        return {}
    result = dict(start=years[0]["start"], end=years[-1]["end"],
                  cagr=round(100 * ((years[-1]["revenue"] / years[0]["revenue"]) ** .5 - 1), 2))
    if all(finite(r.get("op_income")) for r in years):
        margins = [r["op_income"] / r["revenue"] for r in years]
        result["marginChange"] = round(100 * (margins[-1] - margins[0]), 2)
    for key in ("ocf", "net_income", "sbc", "capex", "buyback"):
        if all(finite(r.get(key)) and (key in ("ocf", "net_income") or r[key] >= 0) for r in years):
            result[key] = sum(r[key] for r in years)
    if "ocf" in result:
        if positive(result.get("net_income")):
            result["conversion"] = round(100 * result["ocf"] / result["net_income"], 2)
        if "capex" in result:
            result["fcf"] = result["ocf"] - result["capex"]
            result["positiveYears"] = sum(r["ocf"] > r["capex"] for r in years)
    if "sbc" in result:
        result["sbcPct"] = round(100 * result["sbc"] / sum(r["revenue"] for r in years), 2)
    return result


def reference(row, company, day):
    """Separate prior statement values from the current filing; never substitute them into mandatory checks."""
    if not (company.get("cik") == row["cik"] and company.get("currency") == "USD"):
        return {}
    ref = evaluate(company.get("annual") or [], day)
    quarter = (company.get("quarterly") or [{}])[-1]
    if (quarter.get("end") == row["end"] and quarter.get("revenue") == row["sales"]
            and positive(quarter.get("total_assets")) and finite(quarter.get("total_liabilities"))):
        ref.update(quarterEnd=row["end"], liabilitiesPct=round(100 * quarter["total_liabilities"] / quarter["total_assets"], 2))
    return ref
