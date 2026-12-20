"""Small, optional enrichments after the main dashboard and review requests.

Keep evidence tied to its issuer and filing. Reuse the shared HTTP clients and stop flags.
"""
import datetime as dt
import re
import time
from collections import defaultdict
from itertools import zip_longest

import daily_review
import industry_scan as scan
import industry_track
import review_prices as prices
import sec

# Across all refreshes of one KST day. Cached responses cost no new request.
QUOTE_RUN, QUOTE_DAY = 8, 48
SEC_RUN, SEC_DAY = 4, 16
EVENTS = {"1.03": "파산·법정관리", "3.01": "상장유지 관련 통지", "4.01": "감사인 변경",
          "4.02": "재무제표 정정", "5.02": "임원·이사 변동"}


def facts_for(row, facts, today):
    metrics = daily_review.metrics(row, facts)  # Includes the companyfacts CIK check.
    gaap = facts["facts"]["us-gaap"]

    def amount(key):
        vals = {x["val"] for x in gaap.get(key, {}).get("units", {}).get("USD", [])
                if x.get("accn") == row["acc"] and x.get("end") == row["end"]
                and not x.get("start") and prices.finite(x.get("val"))}
        return vals.pop() if len(vals) == 1 else None

    assets, liabilities = amount("Assets"), amount("Liabilities")
    # Never infer total liabilities by subtracting only parent equity.
    share = 100 * liabilities / assets if prices.positive(assets) and liabilities is not None else None
    return dict(cik=row["cik"], acc=row["acc"], end=row["end"], checked=str(today),
                annual=industry_track.annuals(gaap, row.get("tag"), today),
                liabilitiesPct=share, equity=amount("StockholdersEquity"),
                cashBalance=amount("CashAndCashEquivalentsAtCarryingValue"), metrics=metrics)


def governance_for(row, submissions, today):
    """Do not treat a truncated, mismatched or malformed list as a clean governance report."""
    if (int(submissions["cik"]) != row["cik"] or not isinstance(submissions["tickers"], list)
            or row["t"] not in submissions["tickers"]):
        raise ValueError("SEC 기업 불일치")
    recent = submissions["filings"]["recent"]
    columns = [recent[k] for k in ("form", "filingDate", "accessionNumber", "items")]
    if not columns[0] or len({len(c) for c in columns}) != 1:
        raise ValueError("제출 목록 확인 필요")
    events, proxy = [], None
    oldest = today
    for form, filed, acc, items in zip(*columns):
        date = dt.date.fromisoformat(filed)
        if date > today or not scan.ACC.fullmatch(acc):
            raise ValueError("공시일·접수번호 불일치")
        oldest = min(oldest, date)
        url = f"{sec.ARCHIVE}/{row['cik']}/{acc.replace('-', '')}/{acc}-index.html"
        if (form == "DEF 14A" and prices.recent(filed, today, 450)
                and (not proxy or filed > proxy["date"])):
            proxy = dict(date=filed, url=url)
        if form in ("8-K", "8-K/A") and prices.recent(filed, today, 90):
            if not items or not items.strip() or not all(re.fullmatch(r"\d\.\d{2}", s.strip()) for s in items.split(",")):
                raise ValueError("8-K 항목 확인 필요")
            labels = [EVENTS[i.strip()] for i in items.split(",") if i.strip() in EVENTS]
            if labels:
                events.append(dict(date=filed, url=url, items=labels))
    if (today - oldest).days < 90:
        raise ValueError("90일 공시 확인 필요")
    return dict(cik=row["cik"], eventDate=str(today), events=events, proxy=proxy)


def officers(t, cik, info, today):
    if info.get("symbol") != t:
        return None
    people = []
    for item in info.get("companyOfficers") or []:
        name, title = item.get("name"), item.get("title")
        if isinstance(name, str) and name.strip() and isinstance(title, str) and title.strip():
            people.append(dict(name=name[:100], role=title[:160],
                               url=f"https://finance.yahoo.com/quote/{t}/profile/"))
    if people:
        return dict(cik=cik, date=str(today), people=people[:5])


def alternate(buckets):
    """Interleave industries so that a large sector cannot monopolise the request budget."""
    return [t for batch in zip_longest(*buckets) for t in batch if t]


def expand(data, previous, screen, today, prepared, client, read=None):
    day = str(today)
    ids, rows, groups, sic = prepared
    prior = previous.get("industryCache") or {}
    cache = {"day": day, "attempts": {k: list(v) for k, v in prior.get("attempts", {}).items()}
             if prior.get("day") == day else {}}
    for key, stamp, days in (("quotes", "asof", 7), ("teams", "date", 30), ("governance", "eventDate", 7),
                             ("facts", "checked", 150)):
        cache[key] = {t: x for t, x in prior.get(key, {}).items()
                      if t in ids and ids[t] == x.get("cik") and prices.recent(x.get(stamp), today, days)
                      and (key != "facts" or (t in rows and prices.matches(dict(x, ticker=t), rows[t])))}
    data["industryCache"] = cache
    start = time.monotonic()
    buckets = defaultdict(list)
    for t in sorted(rows):
        group = groups[t]
        sector = scan.industry(sic.get(str(ids[t])))
        if (scan.growth(rows[t]) and sector not in ("금융·부동산", "업종 미확인")
                and len(group["peers"]) >= scan.MIN_PEERS):
            buckets[sector].append(t)

    def rotate(items):
        # Start with another sector each day, including when the prior run exhausted its budget.
        offset = today.toordinal() % len(items) if items else 0
        return items[offset:] + items[:offset]

    targets = alternate(rotate([rotate(names) for names in buckets.values()]))
    attempts = cache["attempts"].setdefault("quotes", [])
    initial = scan.quotes(data, screen, ids, today)
    # Finish a group before requesting the next. Prefer coverage that has never been checked.
    ordered = sorted(targets, key=lambda t: (groups[t]["basis"].startswith("SEC"),
                                              cache["quotes"].get(t, {}).get("checked", "")))
    wanted = list(dict.fromkeys(x for t in ordered for x in (t, *groups[t]["peers"])))
    # Harvest existing responses even if the client has since received a rate limit.
    calls = 0
    for t in sorted(wanted, key=lambda x: x not in client.cache):
        if t not in client.cache:
            if t in attempts or cache["quotes"].get(t, {}).get("checked") == day:
                continue
            if (t in initial and prices.positive(initial[t].get("fpe"))
                    and (initial[t].get("source") == "스크리너" or initial[t].get("checked") == day)):
                continue
            if (client.stopped or calls >= QUOTE_RUN or len(attempts) >= QUOTE_DAY
                    or time.monotonic() - start >= 12):
                break
            attempts.append(t)
            calls += 1
        try:
            info = client.info(t)
            q = prices.from_info(t, ids[t], info, today)
            if q and q["asof"] >= initial.get(t, {}).get("asof", ""):
                cache["quotes"][t] = dict(q, checked=day)
            if t in targets and (team := officers(t, ids[t], info, today)):
                cache["teams"][t] = team
        except Exception:
            cache["failures"] = cache.get("failures", 0) + 1
    cache["quoteRequests"] = calls
    pool = scan.quotes(data, screen, ids, today)
    study = [t for t in targets if scan.valuation(t, groups[t], pool).get("cheap")]
    attempts = cache["attempts"].setdefault("sec", [])
    calls = 0
    # Check unseen reports before refreshing a previously checked proxy and 8-K list.
    for t in sorted(study, key=lambda x: cache["governance"].get(x, {}).get("eventDate", "")):
        row = rows[t]
        for key, url, extract in (
                ("facts", daily_review.FACTS % ids[t], facts_for),
                ("governance", f"{sec.SUBMISSIONS}CIK{ids[t]:010d}.json", governance_for)):
            token = key + ":" + t
            prior_row = cache[key].get(t, {})
            if token in attempts or (prior_row and (key == "facts" or prior_row.get("eventDate") == day)):
                continue
            if (sec.stopped() or calls >= SEC_RUN or len(attempts) >= SEC_DAY
                    or time.monotonic() - start >= 22):
                break
            calls += 1
            attempts.append(token)
            try:
                payload = read(url) if read else sec.get(url, timeout=5).json()
                cache[key][t] = extract(row, payload, today)
            except Exception:
                cache["failures"] = cache.get("failures", 0) + 1
    cache.update(secRequests=calls, stopped=bool(client.stopped or sec.stopped()))
    return cache
