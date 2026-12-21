"""Supplemental questions and historical filing details. No write access to the review state."""
import json
import time
from pathlib import Path

import daily_review
import hidden
import review_prices
import sec

CONFIG = Path(__file__).resolve().parents[1] / "config"
PROFILES = json.loads((CONFIG / "research_profiles.json").read_text(encoding="utf-8"))
EVIDENCE = json.loads((CONFIG / "research_evidence.json").read_text(encoding="utf-8"))
BACKFILL_LIMIT = 4


# Buyer-side context for accelerator, switch and interconnect questions. These are not confirmed contracts.
INFRASTRUCTURE = {"NVDA", "AMD", "ANET", "MRVL", "CSCO", "CRDO", "ALAB"}
BUYERS = ("MSFT", "GOOGL", "AMZN", "META", "ORCL")


def spending(capex, today):
    """Compare a fixed panel of buyers. Partial quarters could otherwise manufacture growth."""
    if (not capex or capex.get("stale") or capex.get("source") != "Yahoo Finance"
            or not review_prices.recent(capex.get("fetched"), today)):
        return None
    firms = {c["ticker"]: c["quarters"] for c in capex.get("companies", []) if c.get("ticker") in BUYERS}
    if len(firms) != len(BUYERS) or len(capex["companies"]) != len(firms):
        return None
    # Same calendar-quarter buckets as the main capex chart (e.g. August is grouped with September).
    for offset in range(3):
        q = today.year * 4 + (today.month - 1) // 3 - offset
        year, month = q // 4, (q % 4 + 1) * 3
        key, old = (f"{y % 100:02}.{month:02}" for y in (year, year - 1))
        if not all(review_prices.positive(c.get(k)) for c in firms.values() for k in (key, old)):
            continue
        rows = [dict(ticker=t, now=firms[t][key], before=firms[t][old]) for t in BUYERS]
        return dict(period=f"{year}-{month:02}", fetched=capex["fetched"], rows=rows)


def income(row, refs):
    """Amounts from matched SEC frames. A later restatement must not change a recorded comparison."""
    if (row.get("scopeConflict") or row.get("tag") not in hidden.SALES or not review_prices.positive(row.get("base"))
            or not review_prices.positive(row.get("sales"))):
        return None
    growth = 100 * (row["sales"] / row["base"] - 1)
    if any(review_prices.finite(s.get("growth")) and abs(s["growth"] - growth) > .01
           for s in (r.get("scale") or {} for r in refs)):
        return None
    result = {k: row[k] for k in ("sales", "base")}
    if all(review_prices.finite(row.get(k)) for k in ("op", "old")):
        margin, prior = 100 * row["op"] / row["sales"], 100 * row["old"] / row["base"]
        expected = dict(margin=margin, before=prior, change=margin-prior)
        if all(not review_prices.finite(s.get(k)) or abs(s[k] - v) <= .051 for r in refs
               for s in [r.get("scale") or {}] for k, v in expected.items()):
            result.update(op=row["op"], old=row["old"])
    return result


def receipt(ticker, cik, refs):
    """Require the same EDGAR document and verbatim excerpt as the reviewed Korean summary."""
    source = EVIDENCE.get(ticker)
    if not source or source["cik"] != cik:
        return None
    for row in refs:
        doc = row.get("annual") or {}
        if source["url"] != doc.get("url") or source["filed"] != doc.get("filed"):
            continue
        if source["field"] == "business":
            text = next((x.get("text") for x in doc.get("evidence", []) if x.get("kind") == 0), None)
        else:
            text = (doc.get("checks") or {}).get(source["field"])
        if text == source["text"]:
            return source


def apply(data, universe, today, previous=None, get=hidden.read):
    """Fill older queue rows gradually. Use the exact filing, never the most recent filing by ticker."""
    state = data.get("dailyReview", {})
    results = {}
    context = spending(data.get("capex"), today)
    old = (previous or {}).get("issuerResearch", {})
    records = [r for b in state.get("bySector", {}).values() for r in b.get("results", [])]
    records.extend(state.get("notes", {}).values())
    # Old filings can still document a historical review. They do not qualify for a fresh quote.
    _, filings, _ = review_prices.issuers(universe, {}, today, filing_days=150)
    started, calls = time.monotonic(), 0
    for item in state.get("queue", []) + state.get("conditional", []):
        t = item["ticker"]
        current = filings.get(t)
        matched = review_prices.matches(item, current)
        identity = current if matched else item
        cik, end = identity.get("cik"), identity.get("end")
        if type(cik) is not int or cik <= 0 or not end or not item.get("acc"):
            continue
        record = dict(cik=cik, end=end, acc=item["acc"])
        profile = PROFILES.get(t)
        if profile and profile["cik"] == cik:
            record["question"] = profile
        refs = [r for r in records if r.get("ticker") == t and r.get("acc") == item["acc"]
                and r.get("cik", cik) == cik and (r.get("scale") or {}).get("end", end) == end
                and r.get("status") in daily_review.REVIEWABLE]
        if not refs:
            continue
        results[t] = record
        if source := receipt(t, cik, refs):
            record["evidence"] = source
        if matched and (amounts := income(current, refs)):
            record["income"] = amounts
        if context and "question" in record and t in INFRASTRUCTURE:
            record["spending"] = context
        if any("dilutedChange" in r.get("metrics", {}) for r in refs):
            continue  # New-format reviews already contain the original filing data.
        saved = old.get(t, {})
        if all(saved.get(k) == record[k] for k in ("acc", "cik", "end")):
            if saved.get("capital") or saved.get("attempted") == str(today):
                record.update({k: saved[k] for k in ("capital", "attempted") if k in saved})
                continue
        if (not matched or universe.get("stale") or universe.get("fetched") != str(today)
                or state.get("paused") or not review_prices.recent(end, today, 150)
                or sec.stopped() or calls >= BACKFILL_LIMIT or time.monotonic() - started >= 25):
            continue
        calls += 1
        record["attempted"] = str(today)
        try:
            m = daily_review.metrics(current, get(daily_review.FACTS % cik))
            # Do not let later extraction overwrite a number used for the original decision.
            if not m["flows"] or any(r.get("metrics", {}).get("cash") not in (None, m["cash"]) for r in refs):
                continue
            record["capital"] = {k: m[k] for k in ("flows", "dilutedChange", "dilutedPremium")}
        except (ValueError, TypeError, KeyError, ArithmeticError, RuntimeError, OSError):
            continue
    data["issuerResearch"] = results
