"""Cash conversion and investment intensity. Values must cover exactly the same period."""
import datetime as dt
import math

import statement_scope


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
            if (x.get("accn") != r["acc"] or type(x.get("val")) not in (int, float)
                    or not math.isfinite(x["val"])):
                continue
            try:
                start = dt.date.fromisoformat(x["start"])
                finish = dt.date.fromisoformat(x["end"])
            except (TypeError, KeyError, ValueError):
                continue
            if 79 <= (finish - start).days <= 376:
                yield (start, finish), x["val"]

    periods = {period for period, _ in amounts(OCF)}
    current = min((p for p in periods if p[1] == end), default=None)
    if current is None:
        return {}

    def summarize(period):
        def value(tag):
            values = {n for dates, n in amounts(tag) if dates == period}
            return values.pop() if len(values) == 1 else None

        revenue = value(r.get("tag"))
        capex = value(CAPEX)
        if r.get("cik") == statement_scope.IREN:
            filed = min((x["filed"] for x in gaap[OCF]["units"]["USD"]
                         if x.get("accn") == r["acc"] and x.get("filed")), default="")
            capex, _, _ = statement_scope.capex(r["cik"], str(period[0]), str(period[1]), capex, filed, r["acc"])
        flow = cash_metrics(value(OCF), capex, value("NetIncomeLoss"), revenue)
        compensation = value("ShareBasedCompensation")
        if compensation is not None and compensation >= 0:
            flow["sbc"] = compensation
            if revenue and revenue > 0:
                flow["sbcPct"] = round(100 * compensation / revenue, 1)
        return dict(start=str(period[0]), end=str(period[1]), **flow)

    result = summarize(current)
    # Both boundaries must match a year earlier in this very filing, including 52/53-week calendars.
    prior = [p for p in periods if all(abs((a-b).days - 365) <= 10 for a, b in zip(current, p))]
    if len(prior) == 1:
        result["prior"] = summarize(prior[0])
    return result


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
