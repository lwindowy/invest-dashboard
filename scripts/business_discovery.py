"""Business-first discovery. Keep the original SIC screen and its records intact."""

import hashlib
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache

import business_signals as signals
import business_taxonomy as lines
import market_demand
from market_basis import keep

VERSION = 1


@lru_cache(maxsize=1)
def revision():
    """Invalidate a warm live cache when offline evidence or rules change.

    Bump the prefix for changes to classification or signal code. Historical
    decisions are sealed separately without reading any issuer mapping.
    """
    h = hashlib.sha256()
    for name in (
        "business_industries.csv",
        "business_profiles.csv",
        "business_products.json",
        "revenue_drivers.json",
    ):
        h.update((lines.CONFIG / name).read_bytes())
    return "1-" + h.hexdigest()[:20]


# Demand is one step away from the supplier. These are potential customers,
# not relationships inferred from company names. A supplier cannot be in
# the buyer panel that qualifies it. No supplier receives part of the spend.
BUYERS = {
    "compute": ("클라우드·데이터센터", "cloud gpu dc"),
    "fab": ("반도체 제조·설계", "chip logic accelerator embedded analog connect dram flash memory foundry"),
    "grid": ("전력 회사·발전사", "power utility independent green"),
    "network": ("통신사", "telecom"),
    "oil": ("석유·가스 생산과 정유", "oil refinery integrated"),
    "mining": ("광산·광물 생산", "gold silver ores coal copper precious rare uranium lithium thermal"),
    "air": ("항공 운송", "airline"),
    "freight": ("철도·도로 화물", "rail trucking"),
    "health": ("병원·검사·의료 서비스", "clinic diagnosis care"),
    "auto": ("완성차", "auto ev"),
    "housing": ("주택 건설", "residential"),
    "food": ("식료품점·외식", "grocery restaurants"),
    "stores": ("백화점·전문점·종합 소매", "dept retail fashion discount"),
    "shipping": ("도매·소매·전자상거래", "online wholesale foodtrade retail itdist"),
}


def channels(rows, day, catalog, *, examples):
    eligible = []
    for r in rows.values():
        b = r["business"]
        if r["family"] == "business" and b["id"] not in lines.INACTIVE and market_demand.accepted(r, day):
            eligible.append((r, b))
    data = {}
    for key, (name, names) in BUYERS.items():
        codes = names.split()
        # Large diversified cloud providers disclose company-wide capex.
        # Use that only as an industry proxy and say so in the UI.
        buyers = [
            r
            for r, b in eligible
            if (b["id"] in codes or key == "compute" and "cloud" in b.get("related", []))
            and catalog[b["id"]]["buyer"] != key
        ]
        field = market_demand.LINKS[key][2]
        now = market_demand.summarize(market_demand.pool(buyers, field), examples=examples)
        data[key] = dict(source=name, field=field, **now)
    return data


def sort_key(r, lane):
    b = r["business"]
    if lane == "value":
        return -b["score"], -b["coverage"], r["cik"]
    if lane == "early":
        return -min(r["perShare"], r["prior"]), -r["growth"], r["cik"]
    if lane == "turn":
        return -r["opMargin"], -r["improvement"], r["cik"]
    return -b["contract"]["lead"], -r["perShare"], r["cik"]


def rank(rows, catalog):
    """Sector ranks are only within a lane and a primary business, never the count of tags."""
    for lane in signals.LANES:
        counters = Counter()
        picks = [r for r in rows.values() if lane in r["business"].get("lanes", ())]
        for r in sorted(picks, key=lambda z: sort_key(z, lane)):
            b = r["business"]
            sector = catalog[b["id"]]["sector"]
            counters[sector] += 1
            b.setdefault("ranks", {})[lane] = counters[sector]


def overview(rows):
    catalog = lines.taxonomy()[0]
    records = [r["business"] for r in rows.values()]
    admitted = [x for x in records if x["id"] not in lines.INACTIVE]
    selected = [x for x in records if x.get("lanes")]
    return dict(
        version=VERSION,
        sectors=len({catalog[x["id"]]["sector"] for x in admitted}),
        industries=len({x["id"] for x in admitted}),
        classified=len(admitted),
        multiple=sum(bool(x.get("related")) for x in records),
        mix=sum(bool(x.get("mix")) for x in records),
        allocated=sum(bool(x.get("weights")) for x in records),
        comparable=sum("peer" in x for x in records),
        checked=sum("checks" in x for x in records),
        selected=len(selected),
        represented=len({catalog[x["id"]]["sector"] for x in selected}),
        counts={k: sum(k in x["lanes"] for x in selected) for k in signals.LANES},
    )


def apply(report, *, labels=None, previous=None, historical=False):
    rows = report["rows"]
    if not rows or len({r["cik"] for r in rows.values()}) != len(rows):
        raise ValueError("business screen requires unique issuers")
    day = date.fromisoformat(report["asof"])
    catalog = lines.taxonomy()[0]
    pool = defaultdict(list)
    old = (previous or {}).get("rows", {})
    for t, r in rows.items():
        if t != r["t"]:
            raise ValueError("inconsistent business identity")
        feed = None if historical else lines.industry_observation(r, day, labels or {}, old.get(t, {}))
        b = r["business"] = lines.classify(r, day, feed=feed, historical=historical)
        peer = catalog[b["id"]]["peer"]
        if stop := signals.blocker(r, b, peer):
            b["stop"] = stop
            continue
        if r["filed"] > report["asof"]:
            raise ValueError("future business input")
        if peer != "-":
            b["pool"] = peer
            pool[peer, r["family"]].append(r)
    buyers = channels(rows, day, catalog, examples=not historical)
    for r in rows.values():
        b = r["business"]
        if "stop" in b:
            continue
        peers = [x for x in pool.get((b.get("pool"), r["family"]), ()) if x["cik"] != r["cik"]]
        b["n"] = len(peers)
        if not historical:
            b["peers"] = [x["t"] for x in sorted(peers, key=lambda x: (abs(x["cap"] - r["cap"]), x["t"]))[:6]]
        driver = catalog[b["id"]]["buyer"]
        signals.assess(r, b, peers, buyers.get(driver, {}), day)
    rank(rows, catalog)
    report["business"] = dict(version=VERSION, catalog=catalog, buyers=buyers)
    if not historical:
        report["business"]["revision"] = revision()
    return overview(rows)


def concise(b):
    result = {k: b[k] for k in ("id", "related", "stop", "score", "ranks", "n", "checks") if k in b}
    cases = b.get("model", {}).get("cases")
    base = cases[1] if cases and cases[1]["mode"] == "profit" else {}
    result.update(
        keep(
            priceMetric=b.get("priceMetric"),
            priceGap=b.get("priceGap"),
            demand=b.get("demand"),
            gap=base.get("gap"),
            discount=b.get("gaps", {}).get("pe"),
            lead=b.get("contract", {}).get("lead"),
            order=b.get("contract", {}).get("rate"),
        )
    )
    return result
