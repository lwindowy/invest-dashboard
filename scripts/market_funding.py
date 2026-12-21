"""Cash scope and one-year funding sensitivity for current operating issuers.

The numbers on a filed cash-flow statement can omit a separately presented
component. Apply exactly the same scope rules as an individual watch note.
No funding estimate is fed back into the historical stock screen.
"""

import statement_scope
import watch_numbers
from market_basis import divide, keep, total
from review_prices import finite, positive

SHOCK = 20


def scoped(book, today):
    if book["cik"] != statement_scope.IREN:
        return book
    # A different accession, date, currency, or a segment-only sales line is
    # not a basis for carrying over the prior equipment bill.
    checked = watch_numbers.equipment_basis(book, today)
    if checked:
        if "equipment" not in checked:
            checked["equipmentPending"] = True
        return checked
    # Known partial figures are not a valid baseline for a future report.
    # Refuse an unverified sales basis for the two reconciled quarters.
    for row in book["quarterly"]:
        pair = statement_scope.CONSOLIDATED.get(row["end"])
        if pair and row.get("revenue") != pair[1]:
            raise ValueError("inconsistent consolidated revenue")
    excluded = {"capex", "fcf", "debt", "debt_due_1y", "debt_current"}
    result = dict(book, equipmentPending=True)
    for k in ("quarterly", "annual"):
        result[k] = [
            {field: value for field, value in r.items() if field not in excluded} for r in book.get(k, [])
        ]
    return result


def nonnegative(row, key):
    if finite(value := row.get(key)) and value >= 0:
        return value


def funding(row, qs):
    if row.get("family") != "business" or not qs or qs[-1]["end"] != row.get("end"):
        return {}
    last = qs[-1]
    current = nonnegative(last, "debt_current")
    due = nonnegative(last, "debt_due_1y")
    # Current debt and contractual long-term maturities overlap. Never add.
    near = max((x for x in (current, due) if x is not None), default=None)
    cash = nonnegative(last, "cash")
    liquid = nonnegative(last, "short_investments")
    op, fcf = row.get("op"), row.get("fcf")
    interest = total(qs[-4:], "interest_expense")
    values = keep(
        current=current,
        due=due,
        near=near,
        investments=liquid,
        cover=divide(cash, near, 1),
        interest=interest if positive(interest) else None,
        service=divide(op, interest, 1),
    )
    if not finite(cash) or not finite(near) or not finite(fcf):
        return values
    if not finite(row.get("ocf")) or not finite(row.get("capex")) or row["capex"] < 0:
        return values
    available = cash - near
    base = available + fcf
    stressed = base - abs(row["ocf"]) * SHOCK / 100
    # No assumption of refinancing, a cash yield, asset sales or access to
    # short-term investments. Stress a negative operating flow downwards too.
    return dict(
        values,
        shock=SHOCK,
        available=available,
        base=base,
        stress=round(stressed, 2),
        **keep(
            withInvestments=round(stressed + liquid, 2) if finite(liquid) else None,
            months=divide(max(0, available), -fcf, 12) if fcf < 0 else None,
        ),
    )
