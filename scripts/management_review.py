"""Evidence-only management assessment. No changes to eligibility, alerts or ranks."""
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re
from statistics import median

import management_guidance
from management_guidance import sec_link
from review_prices import finite, positive, recent

CONFIG = Path(__file__).resolve().parents[1]/"config"
HISTORY = json.loads((CONFIG/"guidance_history.json").read_text())
UNVERIFIED = json.loads((CONFIG/"outlooks.json").read_text())
ACC = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")


def valid(entry, kind, today):
    try:
        issued, end, low, high = entry[:4]
        start, finish = date.fromisoformat(issued), date.fromisoformat(end)
        return (issued == str(start) and end == str(finish) and start <= today and positive(low)
                and positive(high) and low < high < 10**7
                and 1 <= (finish-start).days <= (450 if kind == "year" else 180))
    except (TypeError, ValueError):
        return False


def refresh(previous, statements, today):
    """Retain subsequent watchlist releases, never overwrite a published range with a later one."""
    cache = {}
    for ticker, (cik, _) in management_guidance.ISSUERS.items():
        key = str(cik)
        firm = (statements.get("companies") or {}).get(ticker) or {}
        if firm and firm.get("cik") != cik:
            continue
        extra = previous.get(key, {})
        if recent(extra.get("checked"), today, 180):
            cache[key] = {"checked": extra["checked"]}
        if recent(extra.get("yearChecked"), today, 45):
            cache.setdefault(key, {})["yearChecked"] = extra["yearChecked"]
        for field in ("yearReports", "quarterReports"):
            for end, report in extra.get(field, {}).items():
                if (not recent(end, today, 5*366) or not isinstance(report, list)
                        or len(report) not in ((3, 4) if field == "quarterReports" else (3,))
                        or not finite(report[0]) or report[0] < 0 or not recent(report[1], today, 5*366)
                        or not recent(end, date.fromisoformat(report[1]), 150)
                        or any(not isinstance(k, str) or not ACC.fullmatch(k) for k in report[2:])):
                    continue
                if len(report) == 4:
                    year = cache.get(key, {}).get("yearReports", {}).get(end)
                    if not year or year[1:] != report[1:3] or year[0] < report[0] or report[2] == report[3]:
                        continue
                cache.setdefault(key, {}).setdefault(field, {})[end] = report
        pending = []
        for kind in ("quarter", "year"):
            pending.extend((kind, e) for e in extra.get(kind, []))
        if (firm and not firm.get("stale") and not statements.get("stale")
                and statements.get("fetched") == str(today)):
            pending.extend(management_guidance.latest(ticker, firm))
        for kind, row in pending:
            if (not isinstance(row, list) or len(row) != 5 or not valid(row, kind, today)
                    or not sec_link(cik, row[4]) or (today-date.fromisoformat(row[0])).days > 5*366):
                continue
            saved = HISTORY.get(key, {}).get(kind, {}).get("guides", [])
            if row in saved:
                continue
            dest = cache.setdefault(key, {}).setdefault(kind, [])
            if row not in dest:
                dest.append(row)
    return cache


def classify(actual, low, high):
    return "below" if actual < low else "above" if actual > high else "inside"


def compare(actual, goal):
    center = (goal["low"]+goal["high"])/2
    return dict(state=classify(actual, goal["low"], goal["high"]),
                error=round(100*(actual/center-1), 3))


def reported(row, end, kind, saved, financials, receipt, today, *, year_filed=False):
    """A result becomes knowable on filing, not at period-end. Never mix currencies."""
    # A 10-K may already be available while the quarterly universe still
    # points to Q3. Only an explicit, independently matched 10-K can bridge it.
    if end >= str(today) or (end > row["end"] and not (year_filed and saved)):
        return {}
    result = {}
    if saved:
        value, filed, acc, *nine = saved
        if (not end <= filed <= str(today) or not ACC.fullmatch(acc) or not finite(value)
                or value < 0 or len(nine) > 1 or any(not ACC.fullmatch(k) or k == acc for k in nine)):
            return {}
        if (kind == "quarter" and row["end"] == end and row.get("acc") and
                (acc != row["acc"] or (finite(row.get("sales")) and row["sales"] != value))):
            return dict(conflict=True)
        result.update(actual=value/1e6, filed=filed, acc=acc, source="difference" if nine else "archive")
        if nine:
            result["nine"] = nine[0]
    if (kind == "quarter" and row["end"] == end and receipt and receipt.get("cik") == row["cik"]
            and ACC.fullmatch(receipt.get("acc") or "") and receipt["acc"] == row.get("acc")
            and end <= receipt["filed"] <= str(today) and finite(row.get("sales")) and row["sales"] >= 0):
        if result and (result["acc"] != row["acc"] or result["actual"] != row["sales"]/1e6):
            return dict(conflict=True)
        result.update(actual=row["sales"]/1e6, filed=receipt["filed"], acc=receipt["acc"], source="filing")
    if len(financials) == 1 and (not financials[0].get("filed") or end <= financials[0]["filed"] <= str(today)):
        value = financials[0].get("revenue")
        if finite(value) and value >= 0:
            if result and result["actual"] != value/1e6:
                return dict(conflict=True)
            if not result:
                result.update(actual=value/1e6, source="statement")
    return result


def execution(row, company, today, guides=None, receipts=None, *, kind="quarter", extra=None, receipt=None,
              observed=None):
    """One record per fiscal period. Keep the earliest observed target and every later revision."""
    cik = row["cik"]
    if (row.get("scopeConflict") or company and (cik != company.get("cik") or company.get("currency") != "USD")):
        return []
    key = str(cik)
    archive = HISTORY.get(key, {}) if guides is None else {}
    if archive and row.get("t", archive["t"]) != archive["t"]:
        return []
    reference = archive.get(kind, {})
    entries = list(reference.get("guides", []))
    if kind == "quarter":
        entries.extend((UNVERIFIED if guides is None else guides).get(key, []))
    if archive:
        entries.extend((extra or {}).get(key, {}).get(kind, []))
    if observed:
        # Optional, issuer-matched watchlist disclosures. The public scan
        # supplies no such input and retains its original decision path.
        entries.extend(observed)
    if not entries or not (company or reference or archive):
        return []
    statements = defaultdict(list)
    for q in company.get("annual" if kind == "year" else "quarterly", []):
        statements[q.get("end")].append(q)
    goals = defaultdict(dict)
    ambiguous = set()
    for entry in entries:
        if not valid(entry, kind, today):
            continue
        issued, end, low, high, *links = entry
        proof = (receipts or {}).get(f"{cik}/{issued}/{end}/{low}/{high}", {})
        if (not links and proof.get("periodChecked") and issued <= proof.get("day", "") <= str(today)
                and sec_link(cik, proof.get("url"))):
            links = [proof["url"]]
        if links and (len(links) != 1 or not sec_link(cik, links[0])):
            continue
        url = links[0] if links else (f"https://www.sec.gov/edgar/search/#/dateRange=custom&ciks={cik:010d}"
                                      f"&startdt={issued}&enddt={issued}&forms=8-K")
        goal = dict(issued=issued, end=end, low=low, high=high, url=url, linked=bool(links))
        if goals[end].setdefault(issued, goal) != goal:
            ambiguous.add(end)
    results = []
    for end, by_date in sorted(goals.items()):
        if end in ambiguous:
            continue
        chain = sorted(by_date.values(), key=lambda x: x["issued"])
        first = dict(chain[0])
        first["state"] = "pending" if end >= str(today) else "unknown"
        updates = (extra or {}).get(key, {})
        saved = reference.get("reported", {}).get(end) or updates.get(kind+"Reports", {}).get(end)
        annual = updates.get("yearReports", {}).get(end)
        first.update(reported(row, end, kind, saved, statements[end], receipt, today,
                              year_filed=bool(annual and saved and annual[1:3] == saved[1:3])))
        if "actual" in first:
            first.update(compare(first["actual"], first))
        revisions = []
        previous = first
        for revision in chain[1:]:
            if not first["linked"] or not revision["linked"]:
                continue
            current = revision["low"]+revision["high"]
            prior = previous["low"]+previous["high"]
            revision.update(delta=round((current-prior)/2, 4))
            if "actual" in first:
                revision.update(compare(first["actual"], revision))
            revisions.append(revision)
            previous = revision
        if revisions:
            first["revisions"] = revisions
        results.append(first)
    return results


def summarize(items):
    """Missing outcomes never become misses, and exceeding the ceiling is not precision."""
    linked = [x for x in items if x.get("linked")]
    known = [x for x in linked if finite(x.get("actual"))]
    cuts = [x for x in linked if any(y["delta"] < 0 for y in x.get("revisions", []))]
    result = dict(total=len(linked), n=len(known), missing=sum(x["state"] == "unknown" for x in linked),
                  pending=sum(x["state"] == "pending" for x in linked), cuts=len(cuts),
                  changed=sum(any(y["delta"] for y in x.get("revisions", [])) for x in linked),
                  rescued=sum(x["state"] == "below" and x["revisions"][-1]["state"] != "below" for x in cuts))
    if known:
        result.update(inside=sum(x["state"] == "inside" for x in known),
                      above=sum(x["state"] == "above" for x in known),
                      below=sum(x["state"] == "below" for x in known),
                      bias=round(median(x["error"] for x in known), 2),
                      mae=round(sum(abs(x["error"]) for x in known)/len(known), 2),
                      last=known[-1]["end"])
    return result


def owner_outcomes(book, company):
    """Cash uses have to cover all three years. Missing repurchases are never zero."""
    records = book.get("years", [])
    if (len(records) != 3 or not all(350 <= (date.fromisoformat(b["end"])-date.fromisoformat(a["end"])).days <= 380
                                     for a, b in zip(records, records[1:]))):
        return {}
    result = {}
    for key in ("ocf", "capex", "fcf", "sbc", "buyback", "dividends"):
        if all(finite(r.get(key)) and (key in ("fcf", "ocf") or r[key] >= 0) for r in records):
            result[key] = sum(r[key] for r in records)
    if "fcf" in result:
        result["positive"] = sum(x["fcf"] > 0 for x in records)
        if "sbc" in result:
            result["afterSbc"] = result["fcf"]-result["sbc"]
        if "buyback" in result and "dividends" in result:
            result["afterPayout"] = result["fcf"]-result["buyback"]-result["dividends"]
    if ("sbc" in result and all(positive(x.get("revenue")) for x in records)):
        result["expense"] = round(100*result["sbc"]/sum(x["revenue"] for x in records), 2)
    # Archived statements can use historical share scales. Only use share
    # counts from the split-adjusted financials path, never patch units by size.
    if (book.get("yearsSource") == "watch" and isinstance(company.get("splits"), list)
            and all(positive(x.get("shares_diluted")) and positive(x.get("revenue")) for x in records)):
        shares = [x["shares_diluted"] for x in records]
        result.update(sharesGrowth=round(100*(shares[-1]/shares[0]-1), 2),
                      salesGrowth=round(100*(records[-1]["revenue"]/records[0]["revenue"]-1), 2),
                      perShare=round(100*(records[-1]["revenue"]/shares[-1]/(records[0]["revenue"]/shares[0])-1), 2))
        if "fcf" in result:
            result["cashPerShare"] = [round(x["fcf"]/n, 3) for x,n in zip(records, shares)]
    return result if "fcf" in result or "expense" in result else {}
