"""Small, optional enrichments after the main dashboard and review requests.

Keep evidence tied to its issuer and filing. Reuse the shared HTTP clients and stop flags.
"""
import datetime as dt
import re
import time
from collections import defaultdict
from itertools import zip_longest

import daily_review
import company_research
import contract_demand
import research_signals
import emerging
import industry_scan as scan
import industry_track
import review_prices as prices
import sec

# Across all refreshes of one KST day. Cached responses cost no new request.
QUOTE_RUN, QUOTE_DAY = 8, 48
SEC_RUN, SEC_DAY = 4, 16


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
    years = industry_track.annuals(gaap, row.get("tag"), today)
    quarters = company_research.quarters_from_facts(gaap, row, today)
    return dict(cik=row["cik"], acc=row["acc"], end=row["end"], checked=str(today),
                annual=years, quarterly=quarters, advances=research_signals.read_live(gaap, row, today),
                obligations=research_signals.read_live(gaap, row, today, (contract_demand.TAG,)),
                ttm=company_research.trailing_from_facts(gaap, row, years, quarters, today),
                balance=company_research.balance(amount), pay=company_research.compensation(facts["facts"], today),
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
        if (form in ("DEF 14A", "DEF 14A/A") and prices.recent(filed, today, 450)
                and (not proxy or (filed, form, acc) > (proxy["date"], proxy["form"], proxy["acc"]))):
            proxy = dict(date=filed, url=url, form=form, acc=acc)
        if form in ("8-K", "8-K/A") and prices.recent(filed, today, 90):
            if not items or not items.strip() or not all(re.fullmatch(r"\d\.\d{2}", s.strip()) for s in items.split(",")):
                raise ValueError("8-K 항목 확인 필요")
            codes = [i.strip() for i in items.split(",") if i.strip() in scan.EVENTS]
            if codes:
                events.append(dict(date=filed, acc=acc, form=form, url=url, codes=codes,
                                   items=[scan.EVENTS[k] for k in codes]))
    if (today - oldest).days < 90:
        raise ValueError("90일 공시 확인 필요")
    extra = {}
    documents = recent.get("primaryDocument")
    if isinstance(documents, list) and len(documents) == len(columns[0]):
        forms, amended = [], False
        for (form, filed, acc, _), path in zip(zip(*columns), documents):
            if form not in ("4", "4/A") or not prices.recent(filed, today, 90):
                continue
            if form == "4/A":
                amended = True
                continue
            doc = str(path).split("/")[-1]
            if re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,180}\.xml", doc, re.I):
                forms.append(dict(filingDate=filed, accessionNumber=acc, primaryDocument=doc))
        forms.sort(key=lambda x: (x["filingDate"], x["accessionNumber"]), reverse=True)
        extra.update(forms=forms[:4], amended=amended, formCount=len(forms))
    return dict(cik=row["cik"], eventDate=str(today), events=events, proxy=proxy, **extra)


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
    cache["transactions"] = {}
    for t, board in cache["governance"].items():
        old = prior.get("transactions", {}).get(t, {})
        if old.get("cik") == ids[t] and prices.recent(old.get("checked"), today, 90):
            cache["transactions"][t] = dict(old, reports=dict(old.get("reports", {})))
    data["industryCache"] = cache
    start = time.monotonic()
    buckets, emerging_groups = defaultdict(list), defaultdict(list)
    for t in sorted(rows):
        group = groups[t]
        sector = scan.industry(sic.get(str(ids[t])))
        if sector in ("금융·부동산", "업종 미확인") or rows[t].get("scopeConflict"):
            continue
        if scan.growth(rows[t]) and len(group["peers"]) >= scan.MIN_PEERS:
            buckets[sector].append(t)
        if emerging.signal(rows[t]):
            emerging_groups[sector].append(t)

    def rotate(items):
        # Start with another sector each day, including when the prior run exhausted its budget.
        offset = today.toordinal() % len(items) if items else 0
        return items[offset:] + items[:offset]

    def ready(t):
        # Dated reference results can change collection order only. They never
        # short-circuit the live 10-Q, governance, or price checks.
        if checked := cache["facts"].get(t):
            f = scan.financials(rows[t], checked.get("metrics") or {}, checked)
            return len(emerging.strength(rows[t], f)["clear"]) == 8
        b = company_research.archived(rows[t], today)
        x = b.get("current", {})
        y = b.get("ytd", {})
        inputs = dict(x, cash=y.get("ocf"), fcf=y.get("fcf"), sbcPct=y.get("sbcPct"))
        return len(emerging.strength(rows[t], inputs)["clear"]) == 8

    regular = alternate(rotate([rotate(names) for names in buckets.values()]))
    early = alternate(rotate([rotate(names) for names in emerging_groups.values()]))
    strong = {t for t in early if ready(t)}
    # Reserve space for new issuers with scarce prior data as well.
    early = alternate([[t for t in early if t in strong], [t for t in early if t not in strong]])
    targets = alternate([regular, early])
    attempts = cache["attempts"].setdefault("quotes", [])
    initial = scan.quotes(data, screen, ids, today)
    # Finish a group before requesting the next. Prefer coverage that has never been checked.
    def last_check(t):
        return cache["quotes"].get(t, {}).get("checked", "")

    ordered = alternate([sorted(regular, key=lambda t: (groups[t]["basis"].startswith("SEC"), last_check(t))),
                         sorted(early, key=last_check)])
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
    discounted = [t for t in regular if scan.valuation(t, groups[t], pool).get("cheap")]
    # Lack of forecast EPS must not prevent the first cash flow and governance check.
    def waiting(t):
        return (t in cache["facts"], cache["governance"].get(t, {}).get("eventDate", ""))
    # Once a high-quality issuer has a market cap, try to complete its
    # valuation group with the same cash-flow definition. Keep part of the
    # budget for unknown issuers, including those without forecasts.
    comparable = [p for t in early if t in strong and t in pool
                  for p in groups[t]["peers"] if p in rows and p in pool and p not in cache["facts"]
                  and not rows[p].get("scopeConflict")]
    sequence = [sorted(discounted, key=waiting), sorted(early, key=waiting), comparable]
    study = list(dict.fromkeys(alternate(sequence)))
    attempts = cache["attempts"].setdefault("sec", [])
    calls = 0
    checked_form = False
    # Check unseen reports before refreshing a previously checked proxy and 8-K list.
    for t in study:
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
        # One small non-watchlist filing can use a slot, not an extra allowance.
        # Do not combine amendments or joint filers into an apparent trade.
        board = cache["governance"].get(t) or {}
        watch = (data.get("sec") or {}).get("companies", {}).get(t) or {}
        if (checked_form or not board.get("forms") or board.get("amended") or watch.get("cik") == ids[t]
                or sec.stopped() or calls >= SEC_RUN or len(attempts) >= SEC_DAY
                or time.monotonic() - start >= 22 or (t not in discounted and t not in strong)):
            continue
        entry = cache["transactions"].setdefault(t, dict(cik=ids[t], reports={}))
        for form in board["forms"]:
            acc = form["accessionNumber"]
            if acc in entry["reports"] or "insider:" + acc in attempts:
                continue
            doc = form["primaryDocument"]
            if not scan.ACC.fullmatch(acc) or not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]*\.xml", doc, re.I):
                continue
            url = f"{sec.ARCHIVE}/{ids[t]}/{acc.replace('-', '')}/{doc}"
            attempts.append("insider:" + acc)
            calls += 1
            checked_form = True
            try:
                response = read(url) if read else sec.get(url, timeout=5).content
                if not response:
                    raise ValueError("Form 4 원문 누락")
                entry["reports"][acc] = sec.parse_form4(ids[t], form, content=response, verify=True)
                entry["checked"] = day
            except Exception:
                cache["failures"] = cache.get("failures", 0) + 1
            break
    cache.update(secRequests=calls, stopped=bool(client.stopped or sec.stopped()))
    return cache
