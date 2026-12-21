"""Small per-issuer readings for the watchlist. Never used by the public screener.

SEC identities take precedence. If EDGAR stops, read only the public dataset's
fixed directory, events and statements. A downloaded URL is never requested.
"""

import datetime as dt
import json
import re
import time
from collections import Counter

import filing_backup
import requests
import sec
from review_prices import recent

MAX_SECONDS = 24
PUBLIC_LIMIT = 12
SEC_LIMIT = 4
SYMBOL = re.compile(r"[A-Z][A-Z0-9.-]{0,11}")
ACC = filing_backup.ACC
REPORTS = ("10-Q", "10-K", "20-F", "40-F")
CODES = {**sec.ITEMS, "2.01": "인수·매각 완료", "2.06": "중요 자산 손상", "2.05": "구조조정 비용"}
FORMS = {
    *REPORTS,
    "8-K",
    "6-K",
    "S-3",
    "F-3",
    "S-3ASR",
    "F-3ASR",
    "424B5",
    "424B3",
    "DEF 14A",
    "S-1",
    "F-1",
    "25-NSE",
    "25",
    "NT 10-Q",
    "NT 10-K",
}
READY = ("10-Q", "10-K")


def timestamp(value):
    try:
        stamp = dt.datetime.fromisoformat(value)
        return stamp if stamp.tzinfo else None
    except (ValueError, TypeError):
        return None


def iso(t):
    return t.isoformat(timespec="seconds")


def is_cik(n):
    return type(n) is int and 0 < n < 10**10


def valid_date(date, today, days=5000):
    return isinstance(date, str) and len(date) == 10 and recent(date, today, days)


def public_file(path, deadline):
    if not re.fullmatch(r"(?:tickers|(?:companies|events)/[1-9][0-9]{0,9})\.json", path):
        raise ValueError("unsupported public file")
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError()
    with requests.get(
        filing_backup.BASE + path, timeout=min(seconds, 5), stream=True, allow_redirects=False
    ) as res:
        if res.status_code != 200:
            raise ValueError("public data unavailable")
        buf = bytearray()
        for part in res.iter_content(32768):
            buf.extend(part)
            if len(buf) > 2_000_000 or time.monotonic() >= deadline:
                raise ValueError("public file limit")
    return json.loads(buf)


def identify(directory, ticker):
    item = directory.get(ticker) or {}
    if not SYMBOL.fullmatch(ticker) or not is_cik(item.get("cik")):
        raise ValueError("unknown ticker")
    return item["cik"]


def match(response, ticker, cik):
    if (
        not is_cik(cik)
        or response.get("cik") != cik
        or not isinstance(response.get("tickers"), list)
        or ticker not in response["tickers"]
    ):
        raise ValueError("issuer mismatch")


def archive_link(cik, acc, url):
    if not ACC.fullmatch(str(acc)) or not isinstance(url, str):
        return False
    prefix = f"{sec.ARCHIVE}/{cik}/{acc.replace('-', '')}/"
    return bool(
        url.startswith(prefix)
        and re.fullmatch(r"[\w-][\w.-]{0,240}\.(?:html?|txt|pdf)", url[len(prefix) :], re.ASCII | re.IGNORECASE)
    )


def events(payload, ticker, cik, today, direct=False):
    """Only allow original SEC addresses under this issuer and accession."""
    if direct:
        if str(payload.get("cik")).lstrip("0") != str(cik):
            raise ValueError("SEC identity")
        match(dict(payload, cik=cik), ticker, cik)
        recent_filings = payload["filings"]["recent"]
        cols = [
            recent_filings[k]
            for k in ("filingDate", "form", "reportDate", "items", "accessionNumber", "primaryDocument")
        ]
        if len({len(x) for x in cols}) != 1:
            raise ValueError("uneven columns")
        raw = [
            dict(
                date=day,
                form=form,
                period=end,
                items=(codes or "").split(","),
                accession=acc,
                url=f"{sec.ARCHIVE}/{cik}/{acc.replace('-', '')}/{name}",
            )
            for day, form, end, codes, acc, name in zip(*cols)
        ]
    else:
        match(payload, ticker, cik)
        raw = payload["events"]
    docs = {}
    for record in raw:
        form = record.get("form", "")
        if form.removesuffix("/A") not in FORMS:
            continue
        filed, acc, url = record["date"], record["accession"], record["url"]
        if not valid_date(filed, today, 450):
            continue
        if not archive_link(cik, acc, url) or not isinstance(record.get("items", []), list):
            continue
        end = record.get("period")
        if not valid_date(end, dt.date.fromisoformat(filed), 450):
            end = None
        codes = sorted(
            {v.strip() for v in record.get("items", []) if isinstance(v, str) and v.strip() in CODES}
        )
        item = dict(date=filed, acc=acc, form=form, url=url, codes=codes, end=end)
        exhibits = [
            x.get("url")
            for x in record.get("exhibits", [])
            if x.get("type") == "EX-99.1" and archive_link(cik, acc, x.get("url"))
        ]
        if len(exhibits) == 1 and "2.02" in codes:
            item["exhibit"] = exhibits[0]
        if docs.setdefault(acc, item) != item:
            raise ValueError("ambiguous accession")
    if not docs:
        raise ValueError("no verified filings")
    ordered = sorted(docs.values(), key=lambda r: (r["date"], r["acc"]), reverse=True)
    important = [x for x in ordered if x["form"].removesuffix("/A") in REPORTS]
    releases = [x for x in ordered if any(code in x["codes"] for code in ("2.02", "4.02", "4.01", "5.02"))]
    keep = {i["acc"] for i in ordered[:16] + important[:10] + releases[:8]}
    return [x for x in ordered if x["acc"] in keep]


def cautions(docs, end, today):
    return [
        r
        for r in docs
        if ("4.02" in r["codes"] and valid_date(r["date"], today, 150))
        or (r["form"].endswith("/A") and r["form"][:-2] in REPORTS and (not r["end"] or r["end"] >= end))
    ]


# Field meanings follow SEC financials. No implied zeroes, interpolated share
# counts, reconstructed operating income or annual totals in a quarter.
FIELDS = dict(
    revenue="revenue",
    op_income="operating_income",
    net_income="net_income",
    gross_profit="gross_profit",
    ocf="operating_cash_flow",
    capex="capex",
    debt="total_debt",
    cash="cash",
    short_investments="short_term_investments",
    current_assets="current_assets",
    current_liabilities="current_liabilities",
    sbc="stock_comp",
    buyback="buybacks",
    dividends="dividends_paid",
    rnd="rd_expense",
    inventory="inventory",
    receivables="receivables",
    interest_expense="interest_expense",
    total_assets="total_assets",
    total_liabilities="total_liabilities",
    equity="total_equity_parent",
    equity_total="total_equity_incl_nci",
    debt_due_1y="debt_due_1y",
    debt_current="debt_current",
)


def periods(payload, key, today, *, allow_partial=False):
    rows = payload.get(key) or []
    counts = Counter(x["period_end"] for x in rows)
    checks = payload["checks"]
    shares_ok = (
        checks.get("share_scale") == "ok"
        and not str(checks.get("shares", "")).startswith("invalid")
        and isinstance(payload.get("splits"), list)
        and all(x.get("applied") is True and valid_date(x.get("date"), today, 30000) for x in payload["splits"])
    )
    result = []
    for row in rows:
        end, filed = row["period_end"], row.get("filed")
        if (
            counts[end] != 1
            or not valid_date(end, today)
            or not valid_date(filed, today)
            or filed < end
            or (
                key == "quarterly"
                and row.get("form") not in ("10-Q", "10-K (derived from YTD)")
                and not (allow_partial and row.get("form") == "10-K")
            )
            or (key == "annual" and row.get("form", "10-K") != "10-K")
        ):
            continue
        out = dict(end=end, filed=filed)
        for field, attr in FIELDS.items():
            value = filing_backup.number(row.get(attr))
            stamp = row.get(attr + "_filed", filed)
            if value is not None and valid_date(stamp, today) and stamp >= end:
                out[field] = value
        if allow_partial and out.get("capex", 0) < 0:
            out.pop("capex")
        if (
            out.get("revenue", 0 if allow_partial else -1) < 0
            or out.get("capex", 0) < 0
            or any(out.get(k, 0) < 0 for k in ("cash", "debt", "current_assets", "current_liabilities"))
        ):
            continue
        if "ocf" in out and "capex" in out:
            out["fcf"] = out["ocf"] - out["capex"]
        shares = filing_backup.number(row.get("shares_diluted_adj"))
        issued = row.get("shares_diluted_filled_filed", filed)
        if (
            shares
            and shares > 0
            and row.get("shares_diluted_filled_source") == "shares_diluted"
            and shares_ok
            and not (allow_partial and key == "quarterly" and row["form"] == "10-K")
            and valid_date(issued, today)
            and issued >= end
        ):
            out["shares_diluted"] = shares
        if key == "quarterly" and row["form"] != "10-Q":
            out["derived"] = True
        result.append(out)
    return sorted(result, key=lambda r: r["end"])[-12:]


def statements(payload, ticker, cik, docs, today):
    """Keep the mirror out of SEC financials. Require a matching original report."""
    match(payload, ticker, cik)
    checks = payload.get("checks") or {}
    end = checks.get("latest_quarter_end")
    if (
        not valid_date(end, today, 210)
        or checks.get("reconciles") != "ok"
        or checks.get("revenue") != "ok"
        or payload.get("currency", "USD") != "USD"
        or cautions(docs, end, today)
    ):
        raise ValueError("unresolved accounts")
    qs = periods(payload, "quarterly", today)
    ys = periods(payload, "annual", today)
    if not qs or qs[-1]["end"] != end:
        raise ValueError("missing current period")
    last = qs[-1]
    form = "10-K" if last.get("derived") else "10-Q"
    matching = [r for r in docs if r["form"] == form and r["end"] == end and r["date"] == last["filed"]]
    if len(matching) != 1:
        raise ValueError("unconfirmed report")
    # Keep only derived fourth quarters that add up to the independently
    # disclosed full-year total. Older periods can contain rebased sales.
    for index, q in enumerate(qs):
        if not q.get("derived"):
            continue
        year = next((a for a in ys if a["end"] == q["end"]), None)
        seq = qs[index - 3 : index + 1] if index >= 3 else []
        if (
            not year
            or len(seq) != 4
            or not all(75 <= filing_backup.period_gap(b["end"], a["end"]) <= 105 for a, b in zip(seq, seq[1:]))
            or sum(p["revenue"] for p in seq) != year["revenue"]
        ):
            q["exclude"] = True
        else:
            # An implied fourth quarter must also reconcile field by field.
            # Missing standalone inputs cannot support a cash or earnings claim.
            for field in (
                "ocf",
                "capex",
                "op_income",
                "net_income",
                "sbc",
                "gross_profit",
                "rnd",
                "buyback",
                "dividends",
                "interest_expense",
            ):
                if (
                    field not in year
                    or not all(field in p for p in seq)
                    or sum(p[field] for p in seq) != year[field]
                ):
                    q.pop(field, None)
            if not ("ocf" in q and "capex" in q):
                q.pop("fcf", None)
    qs = [q for q in qs if not q.get("exclude")]
    if not qs or qs[-1]["end"] != end:
        raise ValueError("quarter reconciliation")
    return dict(
        cik=cik, currency="USD", quarterly=qs, annual=ys[-10:], doc=matching[0], checked=str(today), splits=[]
    )


def current_document(docs):
    return max(
        (r for r in docs if r["form"] in READY and r["end"]), key=lambda r: (r["end"], r["date"]), default={}
    )


def cached_events(ticker, cik, company, today):
    """Keep a dated SEC receipt for 6-K filers absent from the 8-K dataset."""
    if company.get("cik") != cik or not company.get("filings"):
        return []
    codes = {label: code for code, label in CODES.items()}
    records = [
        dict(
            date=d.get("date"),
            accession=d.get("acc"),
            url=d.get("url"),
            items=[codes[s] for s in d.get("items", []) if s in codes],
            form=d["form"],
        )
        for d in company["filings"]
        if d.get("form")
    ]
    try:
        return events(dict(cik=cik, tickers=[ticker], events=records), ticker, cik, today)
    except ValueError:
        return []


def in_hours(now, hours):
    return iso(now + dt.timedelta(hours=hours))


def seed(entry, market, data, fin, rows, previous, now):
    """Registration time, market and issuer are part of identity, not just the ticker."""
    t = entry["ticker"]
    old = previous.get(t) or {}
    registered = timestamp(entry.get("addedAt"))
    if registered and registered > now:
        registered = None
    prior = timestamp(old.get("started"))
    if (
        old.get("market") != market
        or old.get("ticker") != t
        or not prior
        or prior > now
        or (timestamp(old.get("evaluated")) or prior) > now
        or (timestamp((old.get("feed") or {}).get("attempted")) or prior) > now
        or registered
        and registered != prior
    ):
        old = {}
    start = registered or timestamp(old.get("started")) or now
    item = dict(ticker=t, market=market, started=iso(start), deadline=in_hours(start, 24))
    if market == "kr":
        return {**old, **item}
    filings = ((data.get("sec") or {}).get("companies") or {}).get(t, {})
    company = (fin.get("companies") or {}).get(t, {})
    scan = rows.get(t, {})
    ids = {x["cik"] for x in (filings, company, scan) if is_cik(x.get("cik"))}
    if len(ids) > 1:
        return dict(item, conflict=True)
    cik = next(iter(ids), old.get("cik"))
    if is_cik(cik):
        item["cik"] = cik
        if old.get("cik") and old["cik"] != cik:
            old = {}
    return {**old, **item, "conflict": False}


class Budget:
    def __init__(self, read, direct):
        self.read = read
        self.direct = direct
        self.until = time.monotonic() + MAX_SECONDS
        self.directory = None
        self.calls = self.primary = self.errors = 0

    def available(self):
        return time.monotonic() < self.until

    def fetch(self, path):
        if self.read is None or self.calls >= PUBLIC_LIMIT or self.errors >= 3 or not self.available():
            raise InterruptedError()
        self.calls += 1
        try:
            result = self.read(path, self.until)
            self.errors = 0
            return result
        except Exception:
            self.errors += 1
            raise

    def lookup(self, t):
        if self.directory is None:
            self.directory = self.fetch("tickers.json")
        return identify(self.directory, t)

    def primary_available(self):
        return self.direct and self.available() and self.primary < SEC_LIMIT and not sec.stopped()

    def check(self, cik):
        self.primary += 1
        return sec.get(f"{sec.SUBMISSIONS}CIK{cik:010d}.json", timeout=5).json()

    def release(self, item, company, docs, today):
        """Reserve at most two slots for one primary exhibit, only after a direct SEC identity match."""
        if (
            self.primary + 2 > SEC_LIMIT
            or time.monotonic() + 10.5 >= self.until
            or not self.primary_available()
        ):
            return
        import research_receipts
        import watch_evidence

        feed = item["feed"]
        newest = watch_evidence.earnings(docs)
        if (
            not newest
            or newest["form"] != "8-K"
            or not valid_date(newest["date"], today, 120)
            or newest["acc"]
            in ((company.get("release") or {}).get("acc"), (feed.get("exhibit") or {}).get("acc"))
        ):
            return
        self.primary += 2
        try:
            result = research_receipts.release(item["cik"], newest["acc"])
            if result:
                url, content = result
                receipt = dict(date=newest["date"], acc=newest["acc"], url=url, text=content[:60000])
                years = (
                    company.get("annual")
                    if company.get("cik") == item["cik"]
                    else (feed.get("backup") or {}).get("annual")
                )
                values = watch_evidence.extract(item["ticker"], item["cik"], receipt, today, years)
                if values:
                    feed["exhibit"] = values
        except Exception:
            # Keep the receipt. Unavailable attachments remain marked as pending.
            return


def update(item, company, now, budget, cached):
    t = item["ticker"]
    today = now.date()
    feed = dict(item.get("feed") or {})
    item["feed"] = feed
    if not item.get("cik"):
        item["cik"] = budget.lookup(t)
    cik = item["cik"]
    primary = False
    docs = []
    if budget.primary_available():
        try:
            payload = budget.check(cik)
            docs = events(payload, t, cik, today, True)
            primary = True
        except Exception:
            pass
    if not docs:
        if any(d["form"] in ("6-K", "20-F", "40-F") for d in cached) and not any(
            d["form"] in READY for d in cached
        ):
            feed.update(kind="retained", docs=cached)
            return
        payload = budget.fetch(f"events/{cik}.json")
        docs = events(payload, t, cik, today)
    old = feed.get("docs", [])
    if old and docs[0]["date"] < old[0]["date"] and valid_date(old[0]["date"], today, 150):
        raise ValueError("older event index")
    feed.update(docs=docs, kind="sec" if primary else "public", checked=iso(now))
    sic = str(payload.get("sic" if primary else "sic_code", ""))
    if re.fullmatch(r"\d{4}", sic):
        feed["sic"] = sic
    for key, field in (("issuer", "name"), ("industry", "sicDescription" if primary else "sic")):
        if isinstance(payload.get(field), str):
            feed[key] = payload[field][:120]
    doc = current_document(docs)
    ref = doc.get("end")
    if primary and not cautions(docs, ref or "", today):
        budget.release(item, company, docs, today)
    if not ref:
        return
    if cautions(docs, ref, today):
        feed.pop("backup", None)
        return
    direct_end = max(
        (q["end"] for q in company.get("quarterly", []) if valid_date(q.get("end"), today)), default=""
    )
    if company.get("cik") == cik and direct_end >= ref:
        feed.pop("backup", None)
        return
    saved = feed.get("backup") or {}
    if saved.get("doc", {}).get("acc") == doc["acc"] and recent(saved.get("checked"), today, 6):
        return
    if not valid_date(ref, today, 210):
        return
    refreshed = statements(budget.fetch(f"companies/{cik}.json"), t, cik, docs, today)
    if refreshed["doc"]["acc"] != doc["acc"]:
        raise ValueError("waiting for latest statement")
    feed["backup"] = refreshed


def collect(config, previous, data, fin, rows, now, read=public_file, direct=True):
    """At most one visit per due issuer. Repeated runs drain the queue in deadline order."""
    items = {}
    work = []
    old_watch = (previous or {}).get("items") or {}
    for market in ("us", "kr"):
        for entry in config["watchlist"].get(market, []):
            t = entry["ticker"]
            item = seed(entry, market, data, fin, rows, old_watch, now)
            items[t] = item
            if market != "us" or item.get("conflict") or not SYMBOL.fullmatch(t):
                continue
            feed = item.get("feed") or {}
            due = timestamp(feed.get("next"))
            if due and now < due <= now + dt.timedelta(hours=12):
                continue
            # Handle newly added issuers before the initial backfill. Issuers
            # waiting for missing feeds cannot starve those never attempted.
            priority = (
                0
                if not feed.get("attempted") and entry.get("addedAt")
                else 1
                if not feed.get("attempted")
                else 2
            )
            work.append((priority, due or timestamp(item["started"]), t))
    budget = Budget(read, direct)
    for _, _, t in sorted(work):
        if not direct and read is None:
            break
        if (
            not budget.available()
            or (budget.calls >= PUBLIC_LIMIT or budget.errors >= 3)
            and not budget.primary_available()
        ):
            break
        item = items[t]
        company = (fin.get("companies") or {}).get(t) or {}
        try:
            primary = ((data.get("sec") or {}).get("companies") or {}).get(t) or {}
            saved = cached_events(t, item.get("cik"), primary, now.date())
            update(item, company, now, budget, saved)
        except InterruptedError:
            # Request ceiling reached between index and company. Resume the
            # incomplete item next run without claiming a successful check.
            break
        except Exception as exc:
            feed = item["feed"] = dict(item.get("feed") or {})
            n = min(5, feed.get("failures", 0) + 1)
            feed.update(
                attempted=iso(now),
                failures=n,
                next=in_hours(now, min(6, 2 ** (n - 1))),
                issue="verify" if isinstance(exc, (KeyError, ValueError, TypeError)) else "network",
            )
        else:
            feed = item["feed"]
            feed.pop("issue", None)
            feed.pop("failures", None)
            feed.update(attempted=iso(now), next=in_hours(now, 2 if feed["kind"] == "sec" else 12))
    return dict(
        version=1, asOf=iso(now), items=items, requests=dict(primary=budget.primary, public=budget.calls)
    )
