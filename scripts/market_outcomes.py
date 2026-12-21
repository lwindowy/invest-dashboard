"""Post-decision identity, stock split and exit checks for the rolling study.

This module is never imported by the selection step. A known cash settlement
is held as cash until the horizon. Unexplained gaps remain in the denominator.
"""

import calendar
import csv
import datetime as dt
import hashlib
import json
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from pathlib import Path

import numpy as np
from exit_study import TERMS, exits
from market_panel import load
from market_units import ANCHOR, BULK_END
from review_prices import positive
from watch_sources import archive_link

QUOTELINKS = "https://github.com/quotelinks/us-delisted-companies/blob/eb0f8e91030a405636098b2c77b44348d5753612/delisted_companies.csv"
QUOTELINKS_HASH = "2985a72aaa9d5985addfae4323dd3b61c8418bfac3f61f9229ff805e887f9316"
SEC_SNAPSHOT = "5a83d26010905e70a70667a9f0c0f80abe8c20c2"
HORIZONS = (6, 12, 36, 60)


def advance(day, months):
    base = dt.date.fromisoformat(day)
    y, m = divmod(base.month - 1 + months, 12)
    end = base.replace(
        year=base.year + y, month=m + 1, day=min(base.day, calendar.monthrange(base.year + y, m + 1)[1])
    )
    return str(end)


def settlements(csv_path):
    data = Path(csv_path).read_bytes()
    if hashlib.sha256(data).hexdigest() != QUOTELINKS_HASH:
        raise ValueError("use the dated Quotelinks CSV with the Form 25 links")
    result = {
        (t, cik): dict(date=str(day), amount=amount, reason=why, kind="cash" if amount else "cancel")
        for (t, cik), (day, amount, why) in exits(json.loads(TERMS.read_bytes())).items()
    }
    seen = set()
    for r in csv.DictReader(data.decode("utf-8-sig").splitlines()):
        if not r["form25_date"] or not r["cik"].isdigit() or not re.fullmatch("[A-Z]{1,5}", r["symbol"]):
            continue
        cik = int(r["cik"])
        key = (r["symbol"], cik)
        if not re.fullmatch(
            r"https://www\.sec\.gov/Archives/edgar/data/" + str(cik) + r"/\d{18}/", r["form25_url"]
        ):
            continue
        if key in seen:
            raise ValueError("non-unique terminal event")
        seen.add(key)
        if key in result:
            result[key].update(url=r["form25_url"])
            continue
        event = dict(date=r["form25_date"], url=r["form25_url"], kind="terms")
        # Only a simple USD cash amount plus an actual closure date and
        # delisting notice. No FX, escrow, CVR, ADS or stock swap guesses.
        found = re.fullmatch(r"\$([0-9]+(?:\.[0-9]+)?) per share in cash", r["terms"])
        if r["payment"] == "cash" and found and r["closed"] and r["announced"]:
            gap = (dt.date.fromisoformat(r["closed"]) - dt.date.fromisoformat(r["form25_date"])).days
            if abs(gap) <= 14 and r["announced"] <= r["closed"] and positive(float(found[1])):
                event.update(kind="reported", reason=r["buyer"], date=r["closed"], amount=float(found[1]))
        result[key] = event
    return result


def actions(panel, folder, ids, *, begin="2021-09-01"):
    """Only outcome support. Missing contemporary records never remove an entry."""
    filings = defaultdict(list)
    for r in load(panel):
        if r["cik"] in ids and r["filed"] >= begin:
            filings[r["cik"]].append((r["filed"], r.get("t"), r["acc"]))
    split = {}
    for cik in ids:
        path = Path(folder) / "companies" / f"{cik}.json"
        if path.exists():
            raw = json.loads(path.read_bytes())
            if raw.get("cik") == cik:
                split[cik] = [s for s in raw.get("splits", []) if s.get("date", "") >= "2022-02-01"]
        events = Path(folder) / "events" / f"{cik}.json"
        if not events.exists():
            continue
        docs = json.loads(events.read_bytes())
        if docs.get("cik") != cik:
            continue
        for item in docs.get("events", []):
            if (
                item["date"] <= "2026-09-30"
                or item["form"] not in ("10-Q", "10-K")
                or not archive_link(cik, item["accession"], item.get("url"))
            ):
                continue
            m = re.fullmatch(r"([a-z]{1,5})-(\d{8})\.htm", item["url"].split("/")[-1], re.I)
            if m and m[2] == str(item.get("period", "")).replace("-", ""):
                filings[cik].append((item["date"], m[1].upper(), item["accession"]))
        filings[cik].sort()
    return filings, split


def adjustment(market, symbol, notice):
    """Find the single daily break corroborated by a filed ratio in its window."""
    q = notice.get("ratio")
    if (
        not positive(q)
        or not notice.get("after")
        or q == 1
        or notice.get("applied") is not True
        or not (notice.get("cover") or notice.get("xbrl") or notice.get("evidence", 0) >= 2)
    ):
        return None
    prices = market.close[symbol]
    lo = max(1, bisect_right(market.days, notice.get("after", "")))
    hi = bisect_right(market.days, notice["date"])
    if hi - lo > 120 or min(abs(q - 1), abs(1 / q - 1)) < 0.2:
        return None
    matches = []
    for i in range(lo, hi):
        if prices[i - 1] <= 0 or prices[i] <= 0:
            continue
        move = prices[i] / prices[i - 1]
        if abs(move - 1) > 0.19 and abs(move * q - 1) < 0.15:
            matches.append(i)
    return (matches[0], q) if len(matches) == 1 else None


def preadjusted(market, symbol, notices, units):
    """Recognize a single confirmed adjustment already in the bulk series.

    Require the historical price ratio *and* matching independent split
    documentation. Do not resolve packages of multiple distributions here.
    """
    scale = units.get(symbol)
    if not positive(scale) or scale == 1:
        return None
    possible = [s for s in notices if (s.get("after") or "") < BULK_END and s.get("date", "") > ANCHOR]
    if len(possible) != 1:
        return None
    n = possible[0]
    q = n.get("ratio")
    if not n.get("after") or not positive(q) or not n.get("applied") or abs(q / scale - 1) > 0.0002:
        return None
    if not (n.get("cover") or n.get("xbrl") or n.get("evidence", 0) >= 2):
        return None
    if adjustment(market, symbol, n) is not None:
        return None
    return n


def continuous(chain, symbol, source, end):
    stamp = source["filed"]
    for day, t, _ in chain:
        if day <= stamp or day > end:
            continue
        if t and t != symbol:
            return False
        if t == symbol:
            if advance(stamp, 7) < day:
                return False
            stamp = day
    return advance(stamp, 7) >= end


def observed(path):
    if path.size == 0 or path[0] <= 0:
        return dict(status="entry")
    if path[-1] <= 0:
        return dict(status="absent")
    good = path[path > 0]
    r = float(good[-1] / good[0])
    return dict(
        status="close",
        gain=round(100 * (r - 1), 5),
        drawdown=round(float(np.min(good / np.maximum.accumulate(good)) - 1) * 100, 4)
        if good.size == path.size
        else None,
    )


class Outcomes:
    def __init__(self, market, filings, split, terms, units=None):
        self.market, self.filings, self.split, self.terms = market, filings, split, terms
        self.units = units or {}
        self.adjustments = {}
        self.included = {}

    def scales(self, cik, t, first, last):
        key = (cik, t)
        if key not in self.adjustments:
            notices = self.split.get(cik, [])
            included = preadjusted(self.market, t, notices, self.units)
            if included:
                self.included[key] = included
            self.adjustments[key] = [(s, adjustment(self.market, t, s)) for s in notices if s is not included]
        scales = {}
        for note, action in self.adjustments[key]:
            if note["date"] <= self.market.days[first] or (note.get("after") or "") >= self.market.days[last]:
                continue
            if not action:
                return None
            idx, ratio = action
            if first < idx <= last:
                if idx in scales:
                    return None
                scales[idx] = ratio
        return scales

    def result(self, row, first, last):
        days = self.market.days
        t, cik = row["t"], row["cik"]
        values = self.market.close.get(t)
        if values is None or not 0 < values[first]:
            return dict(status="entry")
        event = self.terms.get((t, cik))
        status = "close"
        stop = last
        if event and event["date"] <= days[last]:
            if event["date"] <= days[first] or values[last] > 0:
                return dict(status="conflict")
            status = event["kind"]
            if status == "cancel":
                return dict(status=status, gain=-100, drawdown=-100, event=event)
            if "amount" not in event:
                return dict(status="terms", event=event)
            stop = bisect_left(days, event["date"]) - 1
        elif not values[last]:
            return dict(status="absent")
        if not continuous(self.filings.get(cik, ()), t, row, days[stop]):
            return dict(status="identity")
        actions = self.scales(cik, t, first, stop)
        if actions is None:
            return dict(status="split")
        path = values[first : stop + 1].copy()
        if status != "close":
            # Require a final traded price consistent with the simple cash terms.
            if not np.any(path[-8:] > 0) or abs(path[path > 0][-1] / event["amount"] - 1) > 0.20:
                return dict(status="terms", event=event)
            path = np.append(np.trim_zeros(path, "b"), event["amount"])
        for idx, factor in actions.items():
            path[idx - first :] *= factor
        good = path[path > 0]
        # A large overnight discontinuity may be an unrecorded split,
        # spinoff, share swap or an actual jump. Report it as uncertain.
        moves = good[1:] / good[:-1]
        if np.any((moves < 0.56) | (moves > 1.8)):
            return dict(status="break")
        z = observed(path)
        if "gain" in z:
            z["status"] = status
            if status != "close":
                z["event"] = event
            if actions:
                z["splits"] = [[days[i], ratio] for i, ratio in sorted(actions.items())]
            bundled = self.included.get((cik, t))
            if (
                bundled
                and days[first] < min(bundled["date"], BULK_END)
                and days[stop] > bundled.get("after", "")
            ):
                z["adjusted"] = bundled["ratio"]
        return z

    def trial(self, cohort, months):
        days = self.market.days
        first = bisect_right(days, cohort["day"])
        if first == len(days):
            return None
        last = bisect_left(days, advance(days[first], months))
        if last >= len(days):
            return None
        benchmarks = {t: observed(self.market.close[t][first : last + 1]) for t in ("SPY", "QQQ")}
        if any("gain" not in x for x in benchmarks.values()):
            raise ValueError("incomplete benchmark")
        records = []
        for row in cohort["obs"]:
            if "wait" in row:
                continue
            z = self.result(row, first, last)
            records.append(dict(r=row, z=z, entry=float(self.market.close[row["t"]][first])))
        return dict(
            day=cohort["day"],
            start=days[first],
            end=days[last],
            months=months,
            benchmarks=benchmarks,
            records=records,
        )
