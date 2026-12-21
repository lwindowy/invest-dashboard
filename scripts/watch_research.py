"""Per-registration research queue and first publication. Run after the regular decision path."""

import argparse
import datetime as dt
import json
from pathlib import Path

import watch_case as case
import watch_disclosures
import watch_evidence
import watch_history
import watch_markets as markets
import watch_numbers as numbers
import watch_outlooks
import watch_sectors
import watch_sources as sources

KST = dt.timezone(dt.timedelta(hours=9))


def documents(item, data, today):
    """The main SEC list can be newer than the last optional request."""
    t = item["ticker"]
    listing = ((data.get("sec") or {}).get("companies") or {}).get(t) or {}
    feed = item.get("feed") or {}
    docs = (
        {x["acc"]: x for x in sources.cached_events(t, item.get("cik"), listing, today)}
        if item.get("cik")
        else {}
    )
    for x in feed.get("docs", []):
        if sources.valid_date(x.get("date"), today, 450) and sources.archive_link(
            item.get("cik"), x["acc"], x.get("url")
        ):
            docs[x["acc"]] = x
    return sorted(docs.values(), key=lambda x: (x["date"], x["acc"]), reverse=True)


def coverage(note, today):
    picture = note["financial"]
    last = (picture.get("quarters") or [{}])[-1]
    op = note["operations"]
    balances = op.get("balances") or {}
    release = op.get("release") or {}
    review = op.get("review") or {}
    identity = note["identity"]
    return dict(
        quarter="growth" in last and "margin" in last,
        cash="fcf" in last and "cash" in last,
        years="fcf" in (picture.get("capital") or {}),
        shares="perGrowth" in last,
        value=bool(note.get("valuation")),
        profile=bool(identity.get("business") and not identity.get("outdated")),
        filings=any(sources.valid_date(x["date"], today, 150) for x in note["filings"]),
        industry=note["industry"]["key"] != "other",
        people=bool(note["leadership"].get("people") and not note["leadership"].get("verifyPeople")),
        operations=bool(
            op.get("drivers")
            or op.get("orders")
            or op.get("deferred")
            or balances.get("rows")
            and not balances.get("previous")
            or release.get("measures")
            and not release.get("archived")
            or review
            and not review.get("archived")
        ),
    )


def analyze(item, data, fin, rows, now, pool, extras=None, dart=None):
    t = item["ticker"]
    stock = (data.get("stocks") or {}).get(t) or (extras or {}).get(t) or {}
    if stock.get("ticker") != t or stock.get("market") != item["market"]:
        stock = {}
    today = now.date()
    row = rows.get(t, {})
    if row.get("cik") != item.get("cik") or row.get("scopeConflict"):
        row = {}
    docs = [] if item.get("conflict") else documents(item, data, today)
    company = (fin.get("companies") or {}).get(t) or {}
    view = dict(item, feed=dict(item.get("feed", {}), docs=docs))
    picture = numbers.financials(view, stock, company, fin.get("fetched"), today)
    picture = numbers.preserve(item, picture, docs, today)
    if (
        row
        and row.get("end") == picture.get("end")
        and picture.get("quarters")
        and row.get("sales") is not None
    ):
        if row["sales"] != picture["quarters"][-1]["revenue"]:
            picture["mismatch"] = True
    pending = sources.current_document(docs).get("end", "")
    if pending > (picture.get("end") or ""):
        picture["newer"] = pending
    quote = (
        stock if (stock.get("fund") or {}).get("market_cap") else markets.screen_quote(t, pool, item, picture)
    )
    value = numbers.valuation(quote, picture, today)
    markets.context(value, quote, row, rows, pool, today, (data.get("reviewPrices") or {}).get("quotes", {}))
    identity, people = case.identity(item, stock, docs, today)
    industry = watch_sectors.industry(item, stock, data, row, today)
    special = industry["key"] in ("finance", "reit")
    quality = numbers.capital_quality(picture, special=special)
    if quality:
        picture["quality"] = quality
        if (
            value
            and quality.get("equity")
            and value.get("currency") == picture.get("currency")
            and not any(picture.get(k) for k in ("waiting", "mismatch", "newer", "aged"))
        ):
            value["priceBook"] = numbers.ratio(value["market_cap"], quality["equity"], 1)
    if special:
        picture.pop("efficiency", None)
        picture.pop("months", None)
        value.pop("cashYield", None)
        if value.get("comparisons"):
            value["comparisons"] = [x for x in value["comparisons"] if x["metric"] != "screenYield"]
    operations = watch_evidence.operating(item, data, row, company, picture, docs, today)
    balances = (
        watch_disclosures.domestic(item, stock, picture, today)
        if item["market"] == "kr" and not special
        else watch_disclosures.comparable(item, company, picture, docs, today)
    )
    if balances and not balances["previous"]:
        # When a scanned report and an original statement overlap, do not
        # repeat a figure or hide a discrepancy behind a preferred source.
        keep = []
        for part in balances["rows"]:
            key = part["key"]
            available = operations.get(key) if key in ("orders", "deferred") else None
            if not available:
                keep.append(part)
            elif (
                available.get("now", available.get("amount")) != part["amount"]
                or available.get("rate") != part["rate"]
            ):
                operations.pop(key, None)
                operations["uncertain"] = True
        balances["rows"] = keep
    if balances.get("rows"):
        operations["balances"] = balances
    team = case.leadership(item, data, row, people, docs, today)
    watch_outlooks.retain(item, operations, today)
    goals = case.track(item, row, picture, operations, data, today)
    links = [
        dict(d, labels=[sources.CODES[k] for k in d.get("codes", []) if k in sources.CODES]) for d in docs[:10]
    ]
    domestic = case.domestic(item, dart, now)
    if domestic:
        links = domestic.pop("filings")
    note = dict(
        financial=picture,
        valuation=value,
        filings=links,
        domestic=domestic,
        scanned=bool(row),
        identity=identity,
        industry=industry,
        operations=operations,
        leadership=team,
        goals=goals,
        dates=case.calendar(item, stock, docs, operations, goals, now),
        articles=[] if item.get("conflict") else case.articles(stock, now),
    )
    note["cases"] = markets.cases(picture, value, special=special)
    note["reading"] = case.reading(note)
    note["coverage"] = coverage(note, today)
    note["state"] = state(note, item)
    return note


def state(note, item):
    picture = note["financial"]
    if picture.get("blocked") or item.get("conflict"):
        return "hold"
    if not picture.get("quarters"):
        return "waiting"
    if (
        picture.get("aged")
        or picture.get("waiting")
        or picture.get("newer")
        or picture.get("mismatch")
        or note["operations"].get("newRelease")
        or note["operations"].get("uncertain")
        or not all(note["coverage"].values())
    ):
        return "partial"
    return "ready"


def build(
    config, prev, data, fin, scan, *, read=sources.public_file, direct=True, warn=None, screen=None, extras=None
):
    now = sources.timestamp(data["generated_at"]).astimezone(KST)
    rows = {r["t"]: r for r in scan.get("rows", [])} if scan.get("generated_at") == data["generated_at"] else {}
    previous = (prev or {}).get("watchResearch") or {}
    result = sources.collect(config, previous, data, fin, rows, now, read, direct)
    pool = markets.observations(screen, now.date())
    for t, item in result["items"].items():
        try:
            old = (previous.get("items") or {}).get(t) or {}
            dart = (data.get("dart") or {}).get(t)
            if not dart and old.get("started") == item["started"] and old.get("market") == "kr":
                dart = ((prev or {}).get("dart") or {}).get(t)
            note = analyze(item, data, fin, rows, now, pool, extras, dart)
            updated = dict(item)
            watch_history.update(updated, note, now)
            result["items"][t] = updated
        except Exception as exc:
            # A new issuer cannot inherit another company's analysis. A local
            # parser failure should not destroy the last successful version.
            item["interrupted"] = True
            if warn:
                warn(f"관심 기업 분석 {t}", type(exc).__name__)
    comparisons = watch_sectors.peer_inputs(rows, result["items"])
    for t, item in result["items"].items():
        if item.get("interrupted"):
            continue
        note = item["report"]
        try:
            peers = watch_sectors.growth_peers(
                item, rows.get(t, {}), note["financial"], comparisons, now.date()
            )
            if peers:
                note["industry"]["growthPeers"] = peers
        except (KeyError, TypeError, ValueError) as exc:
            if warn:
                warn(f"관심 기업 성장 비교 {t}", type(exc).__name__)
    return result


def replay(folder, online=False):
    """Use a copy of a Pages snapshot. No alerts, no public decisions and no local personal data."""

    def load(name):
        path = folder / (name + ".json")
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    data = load("dashboard")
    config = {"watchlist": data["watchlist"]}
    data["watchResearch"] = build(
        config,
        data,
        data,
        load("financials"),
        load("industry-scan"),
        screen=load("screener"),
        read=sources.public_file if online else None,
        direct=False,
        warn=print,
    )
    path = folder / "dashboard.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8"
    )
    temp.replace(path)
    return data["watchResearch"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--public", action="store_true", help="also request the public filing dataset")
    args = parser.parse_args()
    result = replay(args.folder, args.public)
    for t, item in result["items"].items():
        note = item.get("report") or {}
        print(
            t, note.get("state"), note.get("financial", {}).get("end"), sum(note.get("coverage", {}).values())
        )
