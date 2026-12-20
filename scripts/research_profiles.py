"""Supplemental questions and historical filing details. No write access to the review state."""
import json
import time
from pathlib import Path

import daily_review
import hidden
import review_prices
import sec

PROFILES = json.loads((Path(__file__).resolve().parents[1] / "config/research_profiles.json").read_text(encoding="utf-8"))
BACKFILL_LIMIT = 4


def apply(data, universe, today, previous=None, get=hidden.read):
    """Fill older queue rows gradually. Use the exact filing, never the most recent filing by ticker."""
    state = data.get("dailyReview", {})
    results = {}
    old = (previous or {}).get("issuerResearch", {})
    records = [r for b in state.get("bySector", {}).values() for r in b.get("results", [])]
    records.extend(state.get("notes", {}).values())
    _, filings, _ = review_prices.issuers(universe, {}, today)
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
