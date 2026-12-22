"""Bounded refresh, cache and publication checks for the research-only market screen."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import business_discovery
import business_observations
import market_demand
import market_evidence
import market_publication
import market_screen
import market_sessions
import market_sources
import market_track
from review_prices import finite, positive, recent

VERSION = 1
FILENAME = "market-research.json"
MAX_BYTES = 28_000_000


def encode(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def put(path, content):
    if len(content) > MAX_BYTES:
        raise ValueError("market file too large")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(content)
    tmp.replace(path)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def publish_files(folder, report):
    blob = encode(report)
    fingerprint = digest(blob)
    for name, value in market_publication.files(report, fingerprint):
        put(folder / name, encode(value))
    put(folder / FILENAME, blob)
    return dict(digest=fingerprint, buckets=market_publication.BUCKETS)


def read_cache(path, summary):
    if (
        not path
        or summary.get("version") != VERSION
        or not summary.get("digest")
        or not path.exists()
        or path.stat().st_size > MAX_BYTES
    ):
        return None
    blob = path.read_bytes()
    if digest(blob) != summary["digest"]:
        return None
    report = json.loads(blob)
    if (
        report["version"] != VERSION
        or report["asof"] != summary["asof"]
        or report["generated"] != summary["generated"]
        or len(report["rows"]) != summary["total"]
    ):
        return None
    return report


def business_date(now):
    return str(market_sessions.closed(now.astimezone(market_sources.NY)))


def elapsed(stamp, now):
    try:
        return (now - datetime.fromisoformat(stamp)).total_seconds() / 3600
    except (ValueError, TypeError):
        return 1e9


def collect_due(previous, now):
    target = business_date(now)
    since = elapsed(previous.get("attempt"), now)
    if since < 0:
        raise ValueError("market cache from the future")
    if previous.get("session") != target:
        return True
    if previous.get("failed") or previous.get("lag"):
        return since >= 4
    return since >= 24


def cached_input(old):
    fields = set(old["fields"])
    base = {t: {k: v for k, v in r.items() if k in fields} for t, r in old["rows"].items()}
    return dict(
        day=old["accounts"],
        revision=old["revision"],
        excluded=old["excluded"],
        facts=base,
        skipped=old.get("skipped", {}),
    )


def checkpoint(report, stats):
    """A compact, durable baseline for a missing or delayed large sidecar.

    Never reconstruct a price, filing fact or rank from this subset. These
    fields cover identity, comparison eligibility, alerts and unresolved
    discrepancies, including issuers outside the three selected lists.
    """
    rows = {}
    for t, r in report["rows"].items():
        flags = {}
        if r.get("slot"):
            flags["slot"] = r["slot"]
        if r.get("status") == "candidate":
            flags["status"] = "candidate"
        if r.get("early", {}).get("stage") == "relative":
            flags["early"] = {"stage": "relative"}
        if r.get("step") == "pass":
            flags["step"] = "pass"
        if r.get("attention"):
            flags["attention"] = r["attention"]
        if r.get("discrepancy"):
            flags.update(end=r["end"], discrepancy=r["discrepancy"])
        row = rows[t] = [r["cik"], r["reason"], r.get("acc")]
        if flags:
            row.append(flags)
    return dict(
        asof=report["asof"],
        accounts=report["accounts"],
        rows=rows,
        coverage={k: stats[k] for k in ("total", "priced", "comparable")},
    )


def restore(saved):
    if not saved:
        return None
    rows = {}
    for t, values in saved["rows"].items():
        cik, reason, acc, *extra = values
        if len(extra) > 1 or not market_sources.SYMBOL.fullmatch(t) or not (type(cik) is int and cik > 0):
            raise ValueError("invalid comparison baseline")
        rows[t] = dict(t=t, cik=cik, reason=reason, acc=acc, **(extra[0] if extra else {}))
    if len(rows) != saved["coverage"]["total"] or len({x["cik"] for x in rows.values()}) != len(rows):
        raise ValueError("incomplete comparison baseline")
    return dict(saved, rows=rows)


def overview(rows):
    coverage = Counter(x["status"] for x in rows.values())
    waiting = Counter(x["reason"] for x in rows.values() if x["status"] == "hold")
    return dict(
        total=len(rows),
        comparable=sum("wait" not in x for x in rows.values()),
        priced=sum("price" in x for x in rows.values()),
        sectors=len({x["industry"] for x in rows.values()}),
        count=dict(coverage),
        waiting=dict(waiting),
        early=sum("early" in x for x in rows.values()),
        relative=sum((x.get("early") or {}).get("stage") == "relative" for x in rows.values()),
        sustained=sum("step" in x for x in rows.values()),
        room=sum(x.get("step") == "pass" for x in rows.values()),
        unique=sum(
            "rank" in x or x.get("step") == "pass" or x.get("early", {}).get("stage") == "relative"
            for x in rows.values()
        ),
        tracked=sum("slot" in x for x in rows.values()),
        attention=sum(bool(r.get("attention")) for r in rows.values() if "rank" in r),
    )


def build(inputs, batch, scan, previous, ledger, now, *, events=None, turns=None, growth=None, firsts=None,
          prior_meta=None, prior_panel=None):
    today = now.date()
    day = batch["day"]
    if (
        not recent(day, today, market_sources.MAX_PRICE)
        or not recent(inputs["day"], today, 7)
        or day > business_date(now)
        or not market_sessions.trading(date.fromisoformat(day))
    ):
        raise ValueError("expired market data")
    facts = inputs["facts"]
    market_sources.reference_prices(facts, batch, scan)
    prices = batch["quotes"]
    rows = market_screen.run(market_evidence.reconcile(facts, scan, previous), prices, day)
    demand = market_evidence.enrich(rows, scan, today)
    # An explicit bankruptcy or non-reliance filing overrides the research
    # list. It cannot be a new paper entry while its accounts are in doubt.
    for row in rows.values():
        if set(row.get("attention", ())) & {"1.03", "4.02"}:
            row.update(status="hold", reason="notice")
            row.pop("early", None)
            row.pop("step", None)
            row.pop("reference", None)
            row.pop("rank", None)
        row.pop("slot", None)
    market_screen.rank([r for r in rows.values() if r["status"] == "candidate"])
    channels = market_demand.compare(list(rows.values()), day, examples=True)
    stats = overview(rows)
    if stats["priced"] < len(facts) * 0.5 or stats["comparable"] < len(facts) * 0.1:
        raise ValueError("insufficient market coverage")
    generated = now.isoformat(timespec="seconds")
    lag = day < business_date(now) or not recent(inputs["day"], today, 4)
    updates = events or []
    turns = turns or {}
    growth = growth or {}
    firsts = firsts or {}
    history = {}
    if not lag:
        if previous:
            base = previous.get("coverage") or overview(previous["rows"])
            if stats["priced"] < 0.8 * base["priced"] or stats["comparable"] < 0.75 * base["comparable"]:
                raise ValueError("unusual loss of price or statement coverage")
        # Never synthesize moves from a failed join with a different directory.
        updates = market_track.changes(
            dict(rows=(previous or {}).get("rows", {}), events=updates), rows, str(today)
        )
        history = market_track.confirm_recovered(batch.get("recovered", {}), previous, rows, day)
        ledger = market_track.ledger(ledger, now, day, rows, prices, history=history)
        turns = market_track.ledger(turns, now, day, rows, prices, "discountTurn", history=history)
        growth = market_track.ledger(growth, now, day, rows, prices, "room", history=history)
        firsts = market_track.ledger(firsts, now, day, rows, prices, "initial", history=history)
    report = dict(
        version=VERSION,
        generated=generated,
        asof=day,
        accounts=inputs["day"],
        revision=inputs["revision"],
        excluded=inputs["excluded"],
        skipped=inputs.get("skipped", {}),
        demand=demand,
        channels=channels,
        fields=sorted({k for r in facts.values() for k in r}),
        rows=rows,
    )
    meta = dict(
        version=VERSION,
        generated=generated,
        asof=day,
        accounts=inputs["day"],
        lag=lag,
        ledger=ledger,
        turnLedger=turns,
        growthLedger=growth,
        initialLedger=firsts,
        events=updates,
        **stats,
    )
    if not lag:
        meta["checkpoint"] = checkpoint(report, stats)
    meta["business"] = business_discovery.apply(report, labels=batch.get("industries"), previous=prior_panel)
    business_observations.observe(report, meta, prior_meta or {}, batch, history, now)
    return report, meta


def watch_links(data, rows):
    """Only link exact issuer pairs. A newly added watch can reuse today's file."""
    return {
        t: item["cik"]
        for t, item in data.get("watchResearch", {}).get("items", {}).items()
        if item.get("ticker") == t
        and item.get("market") == "us"
        and not item.get("conflict")
        and type(item.get("cik")) is int
        and item["cik"] > 0
        and rows.get(t, {}).get("cik") == item["cik"]
    }


def publish(data, previous, scan, folder, prior_path, warn=None, *, accounts=None, prices=None):
    _collect(data, previous, scan, folder, prior_path, warn, accounts=accounts, prices=prices)
    meta = data["marketResearch"]
    if meta.get("digest"):
        index = json.loads((folder / market_publication.INDEX).read_bytes())
        meta["watch"] = watch_links(data, index["rows"])


def _collect(data, previous, scan, folder, prior_path, warn=None, *, accounts=None, prices=None):
    """Preserve tracking even if a previous large sidecar cannot be fetched.

    The ledger lives in dashboard.json. The sidecar only contains repeatable,
    public analysis. The rest of the site can still refresh during an outage.
    """
    old = (previous or {}).get("marketResearch", {})
    now = datetime.fromisoformat(data["generated_at"])
    if not now.tzinfo:
        raise ValueError("market time requires a time zone")
    attempted = now.isoformat(timespec="seconds")
    session = business_date(now)
    cached = None
    try:
        if prior_path:
            cached = read_cache(prior_path, old)
        if cached:
            old = dict(old)
            business_observations.upgrade(cached, old, allow_network=prices is None)
        ready = cached and ("initialLedger" in old or old.get("lag") or old.get("failed"))
        if (ready or old.get("failed") and not old.get("digest")) and not collect_due(old, now):
            meta = data["marketResearch"] = dict(old, **publish_files(folder, cached)) if cached else dict(old)
            if cached and not (old.get("lag") or old.get("failed") or old.get("checkpoint")):
                meta["checkpoint"] = checkpoint(cached, old)
            return
        prior = restore(old.get("checkpoint"))
        if not prior and not old.get("lag"):
            prior = cached
        if cached and elapsed(old.get("sourceCheck"), now) < 23 and recent(cached["accounts"], now.date(), 4):
            inputs = cached_input(cached)
            checked = old["sourceCheck"]
        else:
            inputs = (accounts or market_sources.live_accounts)(now.date())
            checked = attempted
        batch = (prices or market_sources.live_prices)(now)
        if any(b and (batch["day"] < b["asof"] or inputs["day"] < b["accounts"]) for b in (prior, cached)):
            raise ValueError("research data moved backward")
        if (
            prior
            and prices is None
            and batch["day"] == session
            and recent(inputs["day"], now.date(), 4)
            and any(old.get(k) for k in ("ledger", "turnLedger", "growthLedger", "initialLedger", "businessLedger"))
        ):
            batch["recovered"] = market_sources.recover_prices(prior["asof"], batch["day"])
        panel, meta = build(
            inputs,
            batch,
            scan or {},
            prior,
            old.get("ledger", {}),
            now,
            events=old.get("events"),
            turns=old.get("turnLedger"),
            growth=old.get("growthLedger"),
            firsts=old.get("initialLedger"),
            prior_meta=old,
            prior_panel=cached,
        )
        if cached and meta["lag"]:
            # A delayed partial update must not silently become the next
            # baseline for additions, removals or new filing alerts.
            data["marketResearch"] = dict(
                old, lag=True, attempt=attempted, session=session, **publish_files(folder, cached)
            )
            return
        if meta["lag"] and old.get("checkpoint"):
            meta["checkpoint"] = old["checkpoint"]
        if roster := market_publication.sp_reference(folder / "map.json", now.date()):
            panel["spReference"] = roster
        data["marketResearch"] = dict(
            meta, attempt=attempted, session=session, sourceCheck=checked, **publish_files(folder, panel)
        )
    except Exception as exc:
        if warn:
            warn("전 산업 발굴 자료", type(exc).__name__)
        fallback = (
            old
            if cached
            else dict(
                version=VERSION,
                ledger=old.get("ledger", {}),
                turnLedger=old.get("turnLedger", {}),
                growthLedger=old.get("growthLedger", {}),
                initialLedger=old.get("initialLedger", {}),
                events=old.get("events", []),
            )
        )
        if cached:
            fallback = dict(fallback, **publish_files(folder, cached))
        elif old.get("checkpoint"):
            fallback["checkpoint"] = old["checkpoint"]
        if not cached:
            business_observations.preserve(fallback, old)
        data["marketResearch"] = dict(fallback, failed=True, attempt=attempted, session=session)


def verify_position(cohort, pos):
    start = pos.get("start")
    expected = market_sessions.next_date(cohort["observed"])
    if not start:
        if set(pos) - {"stop"} or ("marked" in cohort and pos.get("stop") not in ("late", "identity", "entry")):
            raise ValueError("관찰 전 기록 오류")
        return
    day = pos.get("asof", "")
    if (
        start != expected
        or not start <= day <= cohort.get("marked", "")
        or not market_sessions.trading(date.fromisoformat(day))
    ):
        raise ValueError("최초 관찰 시점 오류")
    if not all(positive(pos.get(k)) for k in ("entry", "high", "last")) or (
        pos["high"] < max(pos["entry"], pos["last"])
        or pos.get("gain") != market_track.price_return(pos["last"], pos["entry"])
        or not finite(pos.get("drawdown"))
        or not -100 <= pos["drawdown"] <= 0
    ):
        raise ValueError("전 산업 추적 수익률 오류")
    if "observations" in pos:
        length = 1 if day == start else 2 + len(market_sessions.between(start, day))
        if pos["observations"] <= 0 or pos["gaps"] < 0 or pos["observations"] + pos["gaps"] != length:
            raise ValueError("추적 거래일 수 불일치")
    for key, mark in pos.get("marks", {}).items():
        if key not in {str(n) for n in market_track.STEPS}:
            raise ValueError("확인되지 않은 만기")
        target = market_track.horizon(start, int(key))
        if target > cohort["marked"] or (
            mark != {"stop": "late"}
            and (
                mark.get("day") != target
                or not finite(mark.get("gain"))
                or not finite(mark.get("drawdown"))
                or target > day
                or mark["gain"] < -100
                or not -100 <= mark["drawdown"] <= 0
            )
        ):
            raise ValueError("만기일과 결과 불일치")


def verify_observations(prior, ledger, *, initial=False):
    for month, past in prior.items():
        now = ledger.get(month)
        if not now or any(
            now.get(k) != past.get(k) for k in ("observed", "created", "reference", "selected", "expected")
        ):
            raise ValueError("전 산업 관찰 대상 변경")
        if now.get("marked", "") < past.get("marked", "") or (
            now.get("marked") == past.get("marked")
            and (now["positions"] != past["positions"] if initial else now != past)
        ):
            raise ValueError("추적 시점 또는 기록 변경")
        for t, pos in past["positions"].items():
            if t not in now["positions"]:
                raise ValueError("전 산업 관찰 기업 누락")
            new = now["positions"][t]
            if (pos.get("stop") or "60" in pos.get("marks", {})) and new != pos:
                raise ValueError("종료된 관찰 변경")
            if (
                new.get("asof", "") < pos.get("asof", "")
                or new.get("high", 0) < pos.get("high", 0)
                or new.get("drawdown", 0) > pos.get("drawdown", 0)
            ):
                raise ValueError("과거 관찰 변경")
            if any(new.get(k) != pos[k] for k in ("start", "entry", "stop") if k in pos):
                raise ValueError("최초 관찰 가격 변경")
            if any(new.get("marks", {}).get(k) != v for k, v in pos.get("marks", {}).items()):
                raise ValueError("만기 기록 변경")
    for month, entry in ledger.items():
        selected = entry["selected"]
        names = {r["t"] for r in selected}
        if (
            month != (entry["created"] if initial else entry["observed"][:7])
            or entry["reference"] > entry["observed"]
            or entry.get("expected") != market_sessions.next_date(entry["observed"])
            or not names
            or len(names) != len(selected)
            or len({r["cik"] for r in selected}) != len(names)
            or names.intersection(market_track.BENCHMARKS)
            or set(entry["positions"]) != names.union(market_track.BENCHMARKS)
        ):
            raise ValueError("관찰 대상 식별 오류")
        for mark in entry["positions"].values():
            verify_position(entry, mark)


def verify_firsts(prior, meta, rows=None):
    old = prior.get("initialLedger", {})
    saved = meta.get("initialLedger", {})
    verify_observations(old, saved, initial=True)
    if meta.get("lag") or meta.get("failed"):
        if old != saved:
            raise ValueError("지연 중 첫 비교 이력 변경")
        return
    if rows is None:
        raise ValueError("최초 비교 명단 누락")
    seen = set()
    today = str(datetime.fromisoformat(meta["generated"]).astimezone(market_sources.NY).date())
    for key, group in saved.items():
        previous = old.get(key, {})
        additions = group["later"]
        earlier = previous.get("later", {})
        if group["due"] != [market_track.horizon(group["expected"], n) for n in market_track.STEPS]:
            raise ValueError("최초 비교의 만기 변경")
        if set(additions) - {x["t"] for x in group["selected"]} or any(
            additions.get(k) != v for k, v in earlier.items()
        ):
            raise ValueError("후속 최초 선정 변경")
        if not previous and (
            key != meta["generated"] or group["reference"] != meta["asof"] or "marked" in group
        ):
            raise ValueError("최초 관측일 오류")
        for x in group["selected"]:
            if x["cik"] in seen:
                raise ValueError("최초 비교 기업 중복")
            seen.add(x["cik"])
            t = x["t"]
            r = rows.get(t)
            eligible = r and r["cik"] == x["cik"] and "wait" not in r
            if not previous and (not eligible or x != market_track.initial(r) or group["observed"] != today):
                raise ValueError("최초 비교 판정 불일치")
            if t not in earlier:
                late = None
                if (
                    eligible
                    and not x["flags"] & 15
                    and group["observed"] < today <= group["due"][-1]
                    and market_track.criteria(r) & 15
                ):
                    late = dict(
                        observed=today, reference=meta["asof"], flags=market_track.criteria(r), acc=r["acc"]
                    )
                if additions.get(t) != late:
                    raise ValueError("나중에 통과한 기업 판정 오류")
    if any("wait" not in x and x["cik"] not in seen for x in rows.values()):
        raise ValueError("비교 가능 기업의 최초 관측 누락")


def verify(folder, previous, current):
    old = (previous or {}).get("marketResearch", {})
    meta = current.get("marketResearch", {})
    if not old and not meta:
        return
    if meta.get("version") != VERSION:
        raise ValueError("전 산업 자료 버전 누락")
    for key in ("ledger", "turnLedger", "growthLedger", "businessLedger"):
        verify_observations(old.get(key, {}), meta.get(key, {}))
    if (meta.get("lag") or meta.get("failed")) and meta.get("checkpoint") != old.get("checkpoint"):
        raise ValueError("지연 중 전 산업 비교 기준 변경")
    if not meta.get("digest") and meta.get("failed"):
        business_observations.verify(None, meta, old)
        verify_firsts(old, meta)
        return
    report = read_cache(folder / FILENAME, meta)
    if not report or any(meta[k] != v for k, v in overview(report["rows"]).items()):
        raise ValueError("전 산업 본문과 요약 불일치")
    if not meta.get("failed") and not meta.get("lag") and meta.get("checkpoint") != checkpoint(report, meta):
        raise ValueError("전 산업 비교 기준 불일치")
    market_publication.verify(folder, report, meta, encode)
    business_observations.verify(report, meta, old)
    rows = report["rows"]
    verify_firsts(old, meta, rows)
    if meta.get("watch", {}) != watch_links(current, rows):
        raise ValueError("전 산업 관심기업 연결 불일치")
    ids = {r["cik"] for r in rows.values()}
    if len(ids) != len(rows) or any(
        x["t"] != t or not market_sources.SYMBOL.fullmatch(t) for t, x in rows.items()
    ):
        raise ValueError("발행사 중복")
    slots = Counter(r["industry"] for r in rows.values() if r.get("slot"))
    if max(slots.values(), default=0) > market_screen.SECTOR_SLOTS or slots.total() > market_screen.LIMIT:
        raise ValueError("업종 집중 한도 초과")
    for r in rows.values():
        if r["status"] == "candidate" and (r.get("wait") or r["filed"] > report["asof"] or not r.get("rank")):
            raise ValueError("시점 불일치")


def replay(folder, cache=None):
    data = json.loads((folder / "dashboard.json").read_bytes())
    previous = dict(data)
    scan = json.loads((folder / "industry-scan.json").read_bytes())
    kwargs = {}
    if cache:
        kwargs.update(
            accounts=lambda _: json.loads((cache / "facts.json").read_bytes()),
            prices=lambda _: json.loads((cache / "prices.json").read_bytes()),
        )
    publish(data, previous, scan, folder, folder / FILENAME, print, **kwargs)
    verify(folder, previous, data)
    put(folder / "dashboard.json", encode(data))
    meta = data["marketResearch"]
    print(
        {
            k: meta.get(k)
            for k in ("total", "count", "comparable", "relative", "asof", "accounts", "failed", "lag")
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--cache", type=Path, help="offline replay from normalized inputs only")
    replay(**vars(parser.parse_args()))
