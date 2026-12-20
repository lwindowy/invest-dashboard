"""Cash conversion and investment intensity. Values must cover exactly the same period."""
import datetime as dt
import math


OCF = "NetCashProvidedByUsedInOperatingActivities"
CAPEX = "PaymentsToAcquirePropertyPlantAndEquipment"


def cash_metrics(ocf, capex, income, revenue):
    def valid(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    capex = capex if valid(capex) and capex >= 0 else None
    cash = ocf if valid(ocf) else None
    return dict(cash=cash, capex=capex,
                fcf=cash - capex if cash is not None and capex is not None else None,
                conversion=round(100*cash/income, 1) if cash is not None and valid(income) and income > 0 else None,
                intensity=round(100*capex/revenue, 1) if capex is not None and valid(revenue) and revenue > 0 else None)


def year_to_date(r, gaap):
    """Anchor to the longest current operating cash flow within the same filing."""
    end = dt.date.fromisoformat(r["end"])

    def amounts(tag):
        for x in gaap.get(tag, {}).get("units", {}).get("USD", []):
            if (x.get("accn") != r["acc"] or x.get("end") != r["end"]
                    or not isinstance(x.get("val"), (int, float)) or not math.isfinite(x["val"])):
                continue
            try:
                start = dt.date.fromisoformat(x["start"])
            except (TypeError, KeyError, ValueError):
                continue
            if 79 <= (end - start).days <= 376:
                yield start, x["val"]

    start = min((day for day, _ in amounts(OCF)), default=None)
    if start is None:
        return {}

    def value(tag):
        values = {n for day, n in amounts(tag) if day == start}
        return values.pop() if len(values) == 1 else None

    result = cash_metrics(value(OCF), value(CAPEX), value("NetIncomeLoss"), value(r.get("tag")))
    return dict(start=str(start), end=r["end"], **result)


def trailing(r, company):
    """Separate, supplementary four-quarter view from the long-term SEC collection."""
    if (not company or company.get("currency") != "USD" or company.get("cik") != r["cik"]
            or company.get("stale")):
        return None
    ttm = company.get("ttm") or {}
    if ttm.get("end") != r["end"]:
        return None
    return dict(end=r["end"], **cash_metrics(ttm.get("ocf"), ttm.get("capex"),
                                              ttm.get("net_income"), ttm.get("revenue")))
