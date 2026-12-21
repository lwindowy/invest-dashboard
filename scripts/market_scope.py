"""A counterfactual for missing cash expenditure, with no outcome input.

Keep the original prices, peer medians and universe. Change only one issuer's
missing capex at a time. No ranking or portfolio gets replaced. The alternative
may include intangibles. It is a stress test, not a claim of equivalent scope.
"""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import market_analogs
import market_panel
import market_screen
from market_basis import priced
from market_demand_inputs import DECISIONS
from market_five import frozen
from market_pairs import voters
from market_vintages import supplement, trailing_cash
from review_prices import finite

PPE = "PaymentsToAcquirePropertyPlantAndEquipment"
PRODUCTIVE = "PaymentsToAcquireProductiveAssets"
ALTERNATIVE = (
    PRODUCTIVE,
    "PurchasesOfPropertyAndEquipmentAndIntangibleAssets",
    "PaymentsToAcquirePropertyPlantAndEquipmentAndIntangibleAssets",
    "PaymentsToAcquirePropertyPlantEquipmentAndSoftware",
    "PaymentsToAcquirePropertyAndEquipment",
    "PurchasesOfPropertyAndEquipment",
    "PurchasesOfPropertyPlantAndEquipment",
    "PaymentsForCapitalExpenditures",
)
FIELDS = ("cik", "acc", "basis", "prior", "capex", "ocf", "before", "after", "reason")


def reported(row, previous):
    """Use one nonnegative amount per component, with identical tags in all legs."""
    n = market_panel.DURATIONS[row["fp"]]
    legs = [(row, 0)]
    if n < 4:
        if not previous:
            return
        legs += [(previous, 0), (row, 1)]
    tags = set().union(*(r["amounts"].get(lag, {}) for r, lag in legs))
    if PPE in tags:
        # Do not change the definition when a primary component is missing,
        # negative, or in conflict with another amount.
        tag = PPE
    elif len(tags) == 1:
        tag = next(iter(tags))
        if tag not in ALTERNATIVE:
            return
    else:
        return
    forms = []
    for form, lag in legs:
        amount = form["amounts"].get(lag, {}).get(tag)
        if not finite(amount) or amount < 0:
            return
        f = {k: form[k] for k in ("cik", "submitted", "ending", "fp")}
        f[f"v12_{market_panel.DURATIONS[form['fp']]}_{lag}"] = amount
        forms.append(f)
    prior = None
    if n < 4:
        forms[0].update(forms[2])
        prior = forms[1]
        # The corresponding interim payments must be part of the full year.
        if prior["v12_4_0"] < forms[0][f"v12_{n}_1"]:
            return
    value = trailing_cash(forms[0], prior, 12)
    if finite(value) and value >= 0:
        return dict(basis=tag, prior=previous["adsh"] if n < 4 else None, capex=value)


def totals(filings):
    annual = {}
    for report in filings:
        past = annual.get(report["cik"])
        if proof := reported(report, past):
            yield report["adsh"], proof
        if report["fp"] == "FY" and (not past or report["ending"] > past["ending"]):
            annual[report["cik"]] = report


def filings(enriched, folder):
    import duckdb

    tags = ",".join("'" + k + "'" for k in (PPE, *ALTERNATIVE))
    amounts = defaultdict(lambda: defaultdict(dict))
    with duckdb.connect(config={"memory_limit": "1800MB", "threads": 3}) as db:
        db.execute("SET enable_progress_bar=false")
        db.execute(
            """
        CREATE TABLE filings AS SELECT adsh,cik,ending,submitted,fp,form,
               CASE fp WHEN 'Q1' THEN 1 WHEN 'Q2' THEN 2 WHEN 'Q3' THEN 3 ELSE 4 END n
        FROM read_parquet(?) WHERE submitted BETWEEN '2020-01-01' AND '2025-12-31'
          AND ((form='10-Q' AND fp IN ('Q1','Q2','Q3')) OR (form='10-K' AND fp='FY'))
        """,
            [str(enriched)],
        )
        path = str(folder / "fundamentals_*.parquet")
        raw = db.execute(
            f"""
        WITH matched AS (
           SELECT s.adsh,p.tag,p.value AS amount,
              CASE WHEN s.ending=p.period_end THEN 0
                   WHEN s.n < 4 AND abs(s.ending-p.period_end-365)<=10 THEN 1 END AS lag
           FROM read_parquet(?) p JOIN filings s ON p.adsh=s.adsh AND try_cast(p.cik AS BIGINT)=s.cik
                AND p.form=s.form AND p.period=s.ending AND p.fp=s.fp AND p.qtrs=s.n
           WHERE p.uom='USD' AND p.tag IN ({tags})
        )
        SELECT adsh,lag,tag,
          if(bool_and(coalesce(isfinite(amount),false)) AND min(amount)=max(amount),max(amount),NULL)
        FROM matched WHERE lag IS NOT NULL GROUP BY adsh,lag,tag
        """,
            [path],
        )
        for adsh, lag, tag, value in raw.fetchall():
            amounts[adsh][lag][tag] = value
        data = db.execute("SELECT adsh,cik,ending,submitted,fp FROM filings ORDER BY submitted,adsh")
        for adsh, cik, ending, submitted, fp in data.fetchall():
            yield dict(
                adsh=adsh, cik=cik, ending=ending, submitted=submitted, fp=fp, amounts=amounts.get(adsh, {})
            )


def adjust(row, proof, prior):
    if (
        row.get("wait")
        or row["family"] != "business"
        or "capex" in row
        or "fcf" in row
        or not proof
        or not finite(row.get("ocf"))
    ):
        return None
    f = supplement(row, {"capex": proof["capex"]})
    if "fcf" not in f:
        return None
    f.update(priced(f, row))
    for key in ("rank", "slot", "selection"):
        f.pop(key, None)
    if "peer" in row:
        f.update(market_screen.evaluate(f, row["peer"]))
    if f["status"] == "candidate":
        f["rank"] = True
    return dict(
        cik=row["cik"],
        acc=row["acc"],
        **proof,
        ocf=f["ocf"],
        before=voters(row, prior) & 14,
        after=voters(f, prior) & 14,
        reason=f["reason"],
    )


def simulate(groups, reports, library):
    result = {}
    for group in groups:
        day = group["day"]
        ref = market_analogs.Reference(library, day)
        results = []
        for row in sorted(group["obs"], key=lambda x: x["cik"]):
            if row["filed"] > day:
                raise ValueError("late filing")
            entry = adjust(row, reports.get(row["acc"]), ref)
            if entry:
                results.append([entry[k] for k in FIELDS])
        result[day] = results
    return result


def build(recent, vintage, enriched, quarterly, output):
    groups = list(market_panel.load(recent))
    digest = hashlib.sha256()
    for group in groups:
        digest.update(json.dumps(group, sort_keys=True, separators=(",", ":")).encode())
    if digest.hexdigest() != DECISIONS:
        raise ValueError("unexpected observation set")
    library = market_analogs.load()
    reports = dict(totals(filings(enriched, quarterly)))
    result = dict(columns=FIELDS)
    for era, panels in (("main", groups), ("vintage", frozen(vintage))):
        result[era] = simulate(panels, reports, library)
        rows = [dict(zip(FIELDS, x, strict=True)) for values in result[era].values() for x in values]
        print(
            era, len(rows), Counter(x["basis"] for x in rows), Counter((x["before"], x["after"]) for x in rows)
        )
    raw = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    output.write_bytes(raw)
    print(hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("recent", "vintage", "enriched", "quarterly", "output"):
        cli.add_argument(name, type=Path)
    build(**vars(cli.parse_args()))
