"""Exceptions where a standard XBRL concept covers only part of the business.

The input is the numeric line of a filed statement, never a price, forecast or score.
Keep a link to each source, check the component before adding to it, fail closed
when presentation changes. See docs/research-method.md for the reconciliation.
"""
from datetime import date

IREN = 1878848
AI = "RevenueFromContractWithCustomerExcludingAssessedTax"
TOTAL = "Revenues"
Q1 = "0001878848-26-000066"

# Cumulative dollars, in thousands. PaymentsToAcquirePropertyPlantAndEquipment
# explicitly excludes the separate iren:PaymentsRelatedToComputerHardware line.
# A comparative period uses the same display precision as the latest filing.
# (date filed, accession, PP&E excluding hardware, hardware payments)
PAYMENTS = {
    "2024-06-30": ("2025-08-28", "0001878848-25-000063", 141855, 338054),
    "2024-09-30": ("2025-11-06", "0001878848-25-000081", 105831, 277558),
    "2024-12-31": ("2026-02-05", "0001878848-26-000015", 244890, 326061),
    "2025-03-31": ("2026-05-08", "0001878848-26-000026", 389342, 625413),
    "2025-06-30": ("2025-08-28", "0001878848-25-000063", 573456, 799171),
    "2025-09-30": ("2025-11-06", "0001878848-25-000081", 180307, 100304),
    "2025-12-31": ("2026-02-05", "0001878848-26-000015", 720001, 279708),
    "2026-03-31": ("2026-05-08", "0001878848-26-000026", 1669157, 685777),
    "2026-06-30": ("2026-08-27", "0001878848-26-000052", 2998006, 1335081),
    "2026-09-30": ("2026-11-05", Q1, 2131000, 2693000),
}
# 10-Q for 2026-09-30 reports both years rounded to $1m.
COMPARATIVE = ("2026-11-05", Q1, 180000, 100000)
CONSOLIDATED = {"2025-09-30": (7_000_000, 240_000_000), "2026-09-30": (200_000_000, 228_000_000)}


def correct_frame(row):
    """For an older cache, require the same accession, quarter and both component values."""
    if row.get("cik") != IREN or row.get("tag") != AI:
        return
    if row.get("acc") == Q1 and row.get("end") == "2026-09-30" and (
            row.get("sales"), row.get("base")) == (200_000_000, 7_000_000):
        row.update(sales=228_000_000, base=240_000_000, growth=-5.0,
                   tag=TOTAL, prior=None, scope=Q1)
    elif row.get("end", "") >= "2026-09-30":
        # A new filing showing only the segment cannot be used for comparisons.
        row.update(tag="partial", prior=None)


def capex(cik, start, end, component, asof, accession=None):
    """Return (total, added hardware, filings). A new unverified period is left blank."""
    if cik != IREN or end < "2024-06-30":
        return component, None, []
    missing = (None, None, [])
    current = PAYMENTS.get(end)
    if not current or current[0] > str(asof):
        return missing
    if end == "2025-09-30" and component in (180_000_000, 280_000_000):
        current = COMPARATIVE
    if current[0] > str(asof) or (accession and current[1] != accession and not (
            accession == "0001878848-26-000052" and end in ("2024-06-30", "2025-06-30"))):
        return missing
    parts = current[2:]
    filings = [current[1]]
    year = int(end[:4]) - (end[5:] <= "06-30")
    if start != f"{year}-07-01":
        previous = date.fromordinal(date.fromisoformat(start).toordinal() - 1).isoformat()
        before = PAYMENTS.get(previous)
        if (not before or before[0] > str(asof) or
                not 79 <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= 100):
            return missing
        if previous == "2025-09-30" and component in (540_001_000, 719_709_000):
            before = COMPARATIVE
        if before[0] > str(asof):
            return missing
        filings.append(before[1])
        parts = (parts[0] - before[2], parts[1] - before[3])
    base, hardware = (n * 1000 for n in parts)
    if component not in (base, base + hardware) or min(base, hardware) < 0:
        return missing
    return base + hardware, hardware, filings


def reconcile(company, asof, pct, growth):
    """Recalculate denominators in a fresh or retained USD statement without upgrading its date."""
    if company.get("cik") != IREN or company.get("currency") != "USD":
        return
    notes = []
    for kind in ("annual", "quarterly"):
        rows = company.get(kind) or []
        for i, row in enumerate(rows):
            end, start = row["end"], row["start"]
            if end < "2024-06-30":
                continue
            changes = {}
            if (kind == "quarterly" and end in CONSOLIDATED and str(asof) >= COMPARATIVE[0]
                    and start == end[:4] + "-07-01"):
                partial, total = CONSOLIDATED[end]
                if row.get("revenue") in (partial, total):
                    row.update(revenue=total, scope=Q1)
                    if row.get("cost_of_revenue") is not None:
                        row["gross_profit"] = total - row["cost_of_revenue"]
                    changes.update(segment=partial, total=total, revenueSource=Q1)
            total, added, sources = capex(IREN, start, end, row.get("capex"), asof)
            if added is not None or row.get("capex") is not None or row.get("incompleteCapex"):
                row["capex"] = total
                row["incompleteCapex"] = total is None
                row["fcf"] = row["ocf"] - total if total is not None and row.get("ocf") is not None else None
                changes.update(hardware=added, capex=total, filings=sources)
            if changes:
                notes.append(dict(kind=kind, end=end, **changes))
                rev = row.get("revenue")
                for k, field in (("gross_margin_pct", "gross_profit"), ("op_margin_pct", "op_income"),
                                 ("net_margin_pct", "net_income"), ("fcf_margin_pct", "fcf"),
                                 ("rnd_pct", "rnd"), ("sbc_pct", "sbc"), ("capex_pct", "capex")):
                    row[k] = pct(row.get(field), rev) if rev and rev > 0 else None
            lag = 1 if kind == "annual" else 4
            if i >= lag and abs((date.fromisoformat(end) - date.fromisoformat(rows[i-lag]["end"])).days - 365) <= 20:
                for k in ("revenue", "fcf"):
                    row[k + "_growth_pct"] = growth(row.get(k), rows[i-lag].get(k))
    if notes:
        company["scopeNotes"] = notes
