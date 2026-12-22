"""Read-only inputs for the market-wide screen, separate from public review.

Read SEC-reported facts as republished by the existing EDGAR backup, check
each company against its accession and each close against its trade date.
The trading symbol is never selected by price or subsequent performance.
"""

import csv
import datetime as dt
import io
import json
import re
import time
import zipfile
from collections import Counter
from pathlib import Path
from tempfile import SpooledTemporaryFile
from zoneinfo import ZoneInfo

import market_demand
import market_funding
import market_partial
import market_sessions
import requests
import watch_sources
from market_basis import basis
from review_prices import positive, recent

UNIVERSE = "https://codeload.github.com/loosygoosie/sec-dataset/zip/refs/heads/main"
PRICES = "https://raw.githubusercontent.com/thecaliskan/stock-data/master/stock/"
CAPS = "https://raw.githubusercontent.com/iamping/us-stock-data/main/data/us_rs_list.csv"
FORWARD = "https://raw.githubusercontent.com/fcesterbics/Data_Stock/main/Stock_Screener_PRO.csv"
SYMBOL = re.compile("[A-Z]{1,5}")
LISTING = re.compile("[A-Z]{1,5}(?:-[A-Z0-9]{1,5})?")
NY = ZoneInfo("America/New_York")
MAX_AGE = 150
MAX_PRICE = 6
PREFIX = "sec-dataset-main/data/"


def download(url, limit, deadline):
    """Bounded streams, no redirects, no extraction or execution of third-party code."""
    left = deadline - time.monotonic()
    if left <= 1 or not (
        url in (UNIVERSE, CAPS, FORWARD) or re.fullmatch(re.escape(PRICES) + r"\d{4}-\d\d-\d\d\.json", url)
    ):
        raise ValueError("request outside market data budget")
    file = SpooledTemporaryFile(max_size=8_000_000)
    try:
        with requests.get(url, stream=True, timeout=(4, min(30, left)), allow_redirects=False) as response:
            if response.status_code != 200 or int(response.headers.get("Content-Length", 0)) > limit:
                raise ValueError(f"market data HTTP {response.status_code}")
            for chunk in response.iter_content(131072):
                if file.tell() + len(chunk) > limit or time.monotonic() >= deadline:
                    raise ValueError("market input limit")
                file.write(chunk)
        file.seek(0)
        return file
    except Exception:
        file.close()
        raise


def archive(z):
    names = z.namelist()
    if (
        len(names) > 60000
        or len(names) != len(set(names))
        or sum(x.file_size for x in z.infolist()) > 2_500_000_000
    ):
        raise ValueError("unexpected archive layout")
    revision = z.comment.decode("ascii")
    if not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("unknown dataset revision")

    def read(path):
        info = z.getinfo(PREFIX + path)
        limit = 16_000_000 if path == "manifest.json" else 1_200_000
        if info.file_size > limit or info.is_dir():
            raise ValueError("oversized record")
        return json.loads(z.read(info))

    return read, revision


def raw_directory(folder):
    def read(path):
        return json.loads((Path(folder) / path).read_bytes())

    return read


def parse_manifest(manifest, today):
    stamp = dt.datetime.fromisoformat(manifest["generated_utc"])
    if not stamp.tzinfo or not recent(str(stamp.date()), today, 7):
        raise ValueError("undated or stale accounts")
    entries = manifest["companies"]
    if not isinstance(entries, dict) or not 1000 <= len(entries) <= 50000:
        raise ValueError("incomplete directory")
    if any(
        not isinstance(v, dict)
        or not isinstance(v.get("tickers"), list)
        or any(not isinstance(t, str) for t in v["tickers"])
        for v in entries.values()
    ):
        raise ValueError("invalid company tickers")
    return str(stamp.date()), entries


def symbol(tickers, events):
    # Do not choose between different share classes. Exclude preferred
    # hyphens and other aliases unless one filing explicitly identifies a stock.
    symbols = [t for t in tickers if isinstance(t, str) and SYMBOL.fullmatch(t)]
    if len(symbols) == 1:
        return symbols[0]
    for doc in events.get("events", []):
        if doc.get("form") in ("10-K", "10-Q"):
            code = doc.get("url", "").split("/")[-1].split("-")[0].upper()
            return code if code in symbols else None


def history(data):
    """Three consecutive years and up to eight quarterly observations for drill-down."""
    qs, ys = data["quarterly"], data["annual"][-3:]
    small = [
        [
            q["end"],
            q.get("revenue"),
            q.get("op_income"),
            q.get("net_income"),
            q.get("fcf"),
            q.get("shares_diluted"),
        ]
        for q in qs[-8:]
    ]
    capital = [
        [
            a["end"],
            a.get("ocf"),
            a.get("capex"),
            a.get("buyback"),
            a.get("sbc"),
            a.get("dividends"),
            a.get("shares_diluted"),
        ]
        for a in ys
    ]
    return dict(q=small, years=capital)


def recent_scale(raw, points, day):
    """Recover a contemporary unit only with five actual, mutually consistent EPS pairs.

    Some long series carry a historical scale warning despite clean recent
    periods. A second same-close capitalization will also be required. Never
    clear a level warning, apply an inferred split or fill a missing share.
    """
    if (
        len(points) < 5
        or raw["checks"].get("share_scale") != "suspect:scale"
        or raw["checks"].get("shares") != "ok"
    ):
        return False
    series = points[-5:]
    rows = {q["period_end"]: q for q in raw["quarterly"]}
    if not all(s.get("applied") is True and s["date"] < series[0]["end"] for s in raw.get("splits", [])):
        return False
    nums = []
    for q in series:
        row = rows[q["end"]]
        n = row.get("shares_diluted")
        if (
            not positive(n)
            or n != row.get("shares_diluted_adj")
            or row.get("shares_diluted_filled_source") != "shares_diluted"
            or row.get("shares_diluted_filed", row["filed"]) > day
            or "net_income" not in q
            or "eps_diluted" not in row
            or abs(q["net_income"] / n - row["eps_diluted"]) > max(0.015, abs(row["eps_diluted"]) * 0.05)
        ):
            return False
        nums.append(n)
    if max(nums) / min(nums) > 1.5:
        return False
    for q, n in zip(series, nums):
        q["shares_diluted"] = n
    return True


def notices_for(docs, today):
    """A routine update must never push an unresolved warning off the screen."""
    priority = {"1.02", "1.03", "2.06", "3.01", "4.01", "4.02", "5.02"}
    notices = []
    for r in docs:
        if r.get("codes") and recent(r["date"], today, 180):
            if len(notices) < 6 or priority.intersection(r["codes"]):
                notices.append({k: r[k] for k in ("date", "codes", "url")})
    return notices


def skipped_symbols(directory, accepted, skipped, today):
    """Exact-code help only. Do not carry a price across different share classes."""
    by_issuer = {r["cik"]: t for t, r in accepted.items()}
    result = {}
    for key, info in directory.items():
        if not re.fullmatch("[0-9]{1,10}", key) or int(key) == 0:
            continue
        cik = int(key)
        for t in info.get("tickers", []):
            if not isinstance(t, str) or not LISTING.fullmatch(t) or t in accepted:
                continue
            if t in result:
                result[t] = ["ambiguous"]
            elif other := by_issuer.get(cik):
                result[t] = ["other", cik, other]
            elif code := skipped.get(cik):
                out = [code, cik]
                end = info.get("latest_quarter_end")
                if code == "period" and recent(end, today, 36525) and len(end) == 10:
                    out.append(end)
                result[t] = out
    return result


def collect(read, today, revision, *, deadline=None):
    day, directory = parse_manifest(read("manifest.json"), today)
    counts = Counter(t for x in directory.values() for t in x["tickers"] if SYMBOL.fullmatch(t))
    result, excluded, skipped = {}, Counter(), {}

    def reject(cik, reason):
        excluded[reason] += 1
        skipped[cik] = reason

    for key, info in sorted(directory.items()):
        if deadline and time.monotonic() > deadline:
            raise TimeoutError("market parsing deadline")
        if not re.fullmatch("[0-9]{1,10}", key) or int(key) == 0 or not info.get("tickers"):
            continue
        cik = int(key)
        end = info.get("latest_quarter_end")
        if not recent(end, today, MAX_AGE):
            reject(cik, "period")
            continue
        try:
            events = read(f"events/{key}.json")
            t = symbol(info["tickers"], events)
            if not t or counts[t] != 1:
                reject(cik, "symbol")
                continue
            sic = info.get("sic_code") or ""
            if not re.fullmatch(r"\d{4}", sic) or not 0 < int(sic) < 9000 or sic != events.get("sic_code"):
                reject(cik, "industry")
                continue
            docs = watch_sources.events(events, t, cik, today)
            current = watch_sources.current_document(docs)
            if (
                not current
                or current.get("end") != end
                or current["date"] > day
                or watch_sources.cautions(docs, end, today)
            ):
                reject(cik, "filing")
                continue
            raw = read(f"companies/{key}.json")
            try:
                data = watch_sources.statements(raw, t, cik, docs, today)
            except ValueError:
                if not (data := market_partial.recover(raw, t, cik, docs, today)):
                    raise
            report = data["doc"]
            if report["acc"] != current["acc"]:
                raise ValueError("newer statement")
            filename = report["url"].lower().split("/")[-1]
            matched = bool(
                re.fullmatch(
                    t.lower() + r"[-_]?" + end.replace("-", "") + r"(?:[_x-]?10-?[kq])?\.html?", filename
                )
            )
            qs = data["quarterly"]
            if any(q["filed"] > day for q in qs):
                raise ValueError("future accounts")
            rechecked = not data.get("partial") and recent_scale(raw, qs, day)
            data = market_funding.scoped(data, today)
            qs = data["quarterly"]
            values = basis(sic, qs)
            if data.get("partial"):
                values["partial"] = data["partial"]
                if cash_notes := market_partial.burn(values, qs):
                    values["burn"] = cash_notes
            values.update(market_demand.accounts(qs))
            if funding := market_funding.funding(values, qs):
                values["funding"] = funding
            for field in ("equipment", "equipmentPending"):
                if field in data:
                    values[field] = data[field]
            name = info.get("name")
            if not isinstance(name, str) or not 1 <= len(name) <= 240:
                raise ValueError("company name")
            result[t] = dict(
                t=t,
                cik=cik,
                name=name,
                sic=sic,
                acc=report["acc"],
                filed=report["date"],
                url=report["url"],
                matched=matched,
                rechecked=rechecked,
                events=notices_for(docs, today),
                **history(data),
                **values,
            )
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, FileNotFoundError, OverflowError):
            reject(cik, "checks")
    if len(result) < 1000:
        raise ValueError("insufficient verified statements")
    return dict(
        day=day,
        revision=revision,
        excluded=dict(excluded),
        facts=result,
        skipped=skipped_symbols(directory, result, skipped, today),
    )


def live_accounts(today, get=download):
    deadline = time.monotonic() + 160
    with get(UNIVERSE, 250_000_000, deadline) as file, zipfile.ZipFile(file) as z:
        read, revision = archive(z)
        return collect(read, today, revision, deadline=deadline)


def daily(payload, day, minimum=4000):
    """Entire vintages only, unique positive OHLC and NY trading-day checks."""
    rows = payload["results"]
    if (
        payload.get("status") != "OK"
        or payload.get("resultsCount") != len(rows)
        or not minimum <= len(rows) <= 50000
        or not market_sessions.trading(day)
    ):
        raise ValueError("incomplete daily file")
    counts = Counter(x["T"] for x in rows)
    valid = {}
    for x in rows:
        t = x["T"]
        if dt.datetime.fromtimestamp(x["t"] / 1000, NY).date() != day:
            raise ValueError("mixed quote dates")
        if (
            counts[t] == 1
            and SYMBOL.fullmatch(t)
            and all(positive(x.get(k)) for k in ("c", "o", "h", "l", "v"))
            and x["l"] <= min(x["c"], x["o"]) <= max(x["c"], x["o"]) <= x["h"] < 1e7
            and x["v"] < 1e13
        ):
            valid[t] = dict(price=x["c"], dollars=round(x["c"] * x["v"]))
    if not {"SPY", "QQQ"} <= valid.keys() or len(valid) < minimum:
        raise ValueError("benchmarks not confirmed")
    return valid


def cross_check(data, quotes, *, industries=None):
    """The second table is undated. Admit it only as corroboration of the same close."""
    source = csv.DictReader(io.StringIO(data))
    seen = Counter()
    matches = {}
    labels = {}
    for r in source:
        t = r["Ticker"]
        if t not in quotes:
            continue
        seen[t] += 1
        try:
            close, cap = float(r["Close"]), float(r["Market Cap"])
        except (ValueError, TypeError):
            continue
        if (
            positive(close)
            and 100_000 < cap < 1e14
            and abs(close - quotes[t]["price"]) <= 0.0051
            and r.get("Exchange") in {"NMS", "NYQ", "NGM", "NCM", "ASE", "BTS", "PCX"}
        ):
            matches[t] = cap
            label = r.get("Industry")
            issuer = company_key(r.get("Company Name"))
            if issuer and isinstance(label, str) and 0 < len(label) <= 100:
                labels[t] = (issuer, label.strip())
    valid = {t: v for t, v in matches.items() if seen[t] == 1}
    if industries is not None:
        industries.update({t: label for t, label in labels.items() if t in valid})
    return valid


def company_key(name):
    if not isinstance(name, str) or not name or len(name) > 250:
        return ""
    name = re.sub(r"/[A-Z]{2}/?$", "", name.upper().strip())
    words = re.findall("[A-Z0-9]+", name)
    return "".join(
        w
        for w in words
        if w not in {"THE", "CORPORATION", "CORP", "INC", "INCORPORATED", "LTD", "LIMITED", "PLC"}
    )


def migration_labels(rows):
    """Best-effort labels on a pre-business cache. No replacement prices."""
    quotes = {t: r for t, r in rows.items() if positive(r.get("price"))}
    labels = {}
    try:
        with download(CAPS, 6_000_000, time.monotonic() + 8) as file:
            cross_check(file.read().decode("utf-8-sig"), quotes, industries=labels)
    except (ValueError, TypeError, KeyError, OSError, csv.Error, requests.RequestException):
        return {}
    return labels


def forward_data(text, quotes):
    """Undated file. Check the entire price vintage, then each individual close.

    Never use a fwd multiple as the price or as an implied historical forecast.
    Source and the existing screener may both originate with Yahoo.
    """
    raw = list(csv.DictReader(io.StringIO(text)))
    keys = ("ticker", "shortName", "lastPrice", "marketCap", "forwardPE")
    if not 100 <= len(raw) <= 3000 or any(not all(isinstance(v.get(k), str) for k in keys) for v in raw):
        return {}
    counts = Counter(r["ticker"] for r in raw)
    subset = {}
    observed = aligned = 0
    for v in raw:
        t = v["ticker"]
        if not SYMBOL.fullmatch(t) or counts[t] != 1 or not positive(quotes.get(t, {}).get("price")):
            continue
        try:
            px = float(v["lastPrice"])
        except ValueError:
            continue
        if not positive(px):
            continue
        observed += 1
        if abs(px - quotes[t]["price"]) > 0.0051:
            continue
        aligned += 1
        try:
            cap, forward = float(v["marketCap"]), float(v["forwardPE"])
        except ValueError:
            continue
        key = company_key(v["shortName"])
        if key and positive(cap) and positive(forward) and forward < 1000:
            subset[t] = dict(name=key, cap=cap, forward=round(forward, 4))
    return subset if observed >= 100 and aligned >= 0.75 * observed else {}


def attach_forward(facts, batch):
    for t, v in batch.get("estimates", {}).items():
        r = facts.get(t)
        q = batch["quotes"].get(t)
        if not r or not q or q.get("conflict") or not positive(q.get("price")):
            continue
        key = company_key(r.get("name"))
        if not key or key != v["name"]:
            continue
        cap = q.get("market")
        if not positive(cap) and r.get("matched") and positive(r.get("shares")):
            cap = r["shares"] * q["price"]
        if not positive(cap) or not positive(v.get("cap")) or abs(cap / v["cap"] - 1) > 0.1:
            continue
        if not positive(v.get("forward")):
            continue
        if positive(q.get("forward")):
            if abs(q["forward"] / v["forward"] - 1) > 0.1:
                q.pop("forward", None)
                q["forwardSource"] = "conflict"
        else:
            q.update(forward=v["forward"], forwardSource="screen")


def recover_prices(after, before, get=download):
    """Try the most recent five missing sessions once. No substitution of nearby dates."""
    result = {}
    deadline = time.monotonic() + 18
    for day in market_sessions.between(after, before)[-5:]:
        if time.monotonic() >= deadline:
            break
        try:
            with get(f"{PRICES}{day}.json", 8_000_000, deadline) as file:
                result[day] = daily(json.load(file), dt.date.fromisoformat(day))
        except (ValueError, TypeError, KeyError, IndexError, OverflowError, OSError, requests.RequestException):
            continue
    return result


def live_prices(now, get=download):
    deadline = time.monotonic() + 35
    market_time = now.astimezone(NY)
    last = market_sessions.closed(market_time)
    for lag in range(6):
        day = last - dt.timedelta(days=lag)
        if not market_sessions.trading(day) or time.monotonic() >= deadline:
            continue
        try:
            with get(f"{PRICES}{day}.json", 8_000_000, deadline) as file:
                quotes = daily(json.load(file), day)
        except (ValueError, TypeError, KeyError, IndexError, OverflowError, OSError, requests.RequestException):
            continue
        industries = {}
        try:
            with get(CAPS, 6_000_000, deadline) as file:
                market = cross_check(file.read().decode("utf-8-sig"), quotes, industries=industries)
            for t, cap in market.items():
                quotes[t]["market"] = cap
        except (ValueError, TypeError, KeyError, OSError, csv.Error, requests.RequestException):
            pass
        result = dict(day=str(day), quotes=quotes, industries=industries)
        try:
            with get(FORWARD, 2_000_000, deadline) as file:
                result["estimates"] = forward_data(file.read().decode("utf-8-sig"), quotes)
        except (ValueError, TypeError, KeyError, OSError, csv.Error, requests.RequestException):
            pass
        return result
    raise ValueError("no complete US market file")


def reference_prices(facts, batch, scan):
    """Attach independent same-day vendor quotes only to matching issuer pairs."""
    today = dt.date.fromisoformat(batch["day"])
    pairs = {x["t"]: x for x in scan.get("rows", [])}
    for t, r in facts.items():
        q = batch["quotes"].get(t)
        existing = scan.get("quotes", {}).get(t, {})
        price = existing.get("price")
        row = pairs.get(t, {})
        if (
            not q
            or not positive(price)
            or row.get("cik") != r["cik"]
            or existing.get("cik") != r["cik"]
            or not recent(existing.get("asof"), today, 0)
            or abs(q["price"] - price) > max(0.01, 0.001 * price)
        ):
            continue
        if positive(existing.get("fpe")) and existing["fpe"] < 1000:
            q["forward"] = existing["fpe"]
            q["forwardSource"] = "daily"
        if positive(cap := existing.get("market_cap")):
            if positive(q.get("market")) and abs(cap / q["market"] - 1) > 0.1:
                q["conflict"] = True
            else:
                q.update(market=cap, vendor=True)
    attach_forward(facts, batch)
