"""Business lines for the opportunities board. Profiles never carry investment signals.

A CIK is required for issuer mappings. The archived rule uses the same SIC
crosswalk but cannot see profiles, live market labels, themes or present-day
product data. Conflicting, vague and excluded lines have no peer pool.
"""

import csv
import re
from collections import Counter
from datetime import date
from functools import lru_cache
from pathlib import Path

import business_products
import market_demand
from market_sources import SYMBOL, company_key
from review_prices import finite, recent

CONFIG = Path(__file__).resolve().parents[1] / "config"
HOLD = "분류 보류"
INACTIVE = {"unresolved", "excluded"}
PROFILE_DAYS = 550
LABEL_DAYS = 90
# Only exact lines identifying what was sold. End markets such as "data
# center" or "automotive" do not identify the product made by a supplier.
PRODUCTS = {
    "AI 클라우드 서비스": "gpu",
    "AI 클라우드 리스": "gpu",
    "비트코인 채굴": "mining",
    "ai cloud services": "gpu",
    "ai cloud lease": "gpu",
    "gpu cloud": "gpu",
    "bitcoin mining": "mining",
    "bitcoin mining revenue": "mining",
    "colocation services": "dc",
    "space systems": "space",
    "spacecraft solutions revenue": "space",
    "launch services": "launch",
    "launch revenue": "launch",
    "data center cooling solutions": "cooling",
    "cybersecurity software": "security",
    "cybersecurity": "security",
    "managed security service practice (mssp)": "security",
    "software as a service (saas)": "saas",
    "payments": "payments",
    "online advertising": "ads",
    "advertising": "ads",
    "electric utility": "power",
    "grid infrastructure": "grid",
    "grid automation": "grid",
    "industrial robots": "robot",
    "electric vehicles": "ev",
    "solar modules": "solar",
    "energy storage systems": "storagegrid",
    "semiconductor equipment": "equipment",
    "dram": "dram",
    "nand flash": "flash",
    "copper": "copper",
    "gold": "gold",
    "silver": "silver",
    "uranium": "uranium",
    "insurance brokerage": "broker",
    "network & ai security": "security",
    "application software": "apps",
    "aws": "cloud",
    "public cloud": "cloud",
    "private cloud": "cloud",
    "cloud services": "cloud",
    "hpc leasing": "dc",
    "digital colocation revenue": "dc",
    "datacenter hosting": "dc",
    "subsea robotics member": "robot",
    "power discrete": "analog",
    "power ic": "analog",
    "analog": "analog",
    "embedded processing": "embedded",
    "mixed-signal microcontrollers": "embedded",
    "single wafer cleaning, tahoe and semi-critical cleaning equipment": "equipment",
    "regulated water": "water",
    "regulated natural gas": "gas",
    "crude oil sales": "oil",
    "oil sales": "oil",
    "natural gas sales": "oil",
    "natural gas and ngl sales": "oil",
    "oil & gas royalties": "royalties",
    "coal royalties": "royalties",
    "industrial coatings": "coat",
    "global architectural coatings": "coat",
    "performance coatings": "coat",
    "stainless steel": "steel",
    "carbon steel": "steel",
    "aluminum": "aluminum",
    "graphite electrodes": "carbon",
    "airfreight services": "freight",
    "ocean freight and ocean services": "freight",
    "contract logistics": "freight",
    "overnight air cargo": "freight",
    "regional airline": "airline",
    "commercial aircraft, engines and parts": "aircraft",
    "home building segment": "residential",
    "mortgage banking": "mortgage",
    "investment management fees": "asset",
    "acute care hospital services": "clinic",
    "behavioral health services": "clinic",
    "clinic revenue": "clinic",
    "generic pharmaceutical products": "specialdrug",
    "clear aligner": "dental",
    "footwear": "shoes",
    "company-owned restaurant sales": "restaurants",
    "expedia group (“eg”) advertising": "ads",
    "trivago advertising": "ads",
    "온라인 매장": "online",
    "광고": "ads",
}
PRODUCTS = {k.casefold(): v for k, v in PRODUCTS.items()}


def _rows(name):
    with (CONFIG / name).open(encoding="utf-8", newline="") as src:
        yield from csv.DictReader(src)


@lru_cache(maxsize=1)
def taxonomy():
    catalog, sic, feed = {}, {}, {}
    for row in _rows("business_industries.csv"):
        key = row["id"]
        if (
            not re.fullmatch("[a-z]+", key)
            or key in catalog
            or not row["sector"]
            or not row["industry"]
            or row["buyer"]
            and row["buyer"] not in market_demand.LINKS
        ):
            raise ValueError(f"invalid business line {key}")
        catalog[key] = {k: row[k] for k in ("sector", "industry", "peer", "buyer")}
        for code in row["sic"].split():
            if code in sic or not re.fullmatch("[0-9]{4}", code):
                raise ValueError(f"ambiguous SIC {code}")
            sic[code] = key
        for label in row["industryFeed"].split("|"):
            if label:
                if label in feed:
                    raise ValueError(f"ambiguous industry label {label}")
                feed[label] = key
    if (
        len({v["sector"] for v in catalog.values()} - {HOLD}) != 15
        or not set(PRODUCTS.values()) <= catalog.keys()
        or not all(v["peer"] in catalog or v["peer"] == "-" for v in catalog.values())
    ):
        raise ValueError("unknown business peer or product")
    return catalog, sic, feed


@lru_cache(maxsize=1)
def profiles():
    """Editorial primary and adjacent businesses. Filing identifies the issuer,
    not an attestation by the SEC about a particular theme or percentage.
    """
    catalog = taxonomy()[0]
    result = {}
    for item in _rows("business_profiles.csv"):
        cik = int(item["cik"])
        names = [item["primary"], *item["related"].split()]
        if (
            cik in result
            or cik <= 0
            or not SYMBOL.fullmatch(item["ticker"])
            or not company_key(item["issuer"])
            or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", item["accession"])
            or not re.fullmatch(r"\d{4}", item["sic"])
            or len(set(names)) != len(names)
            or not set(names) <= catalog.keys() - INACTIVE
        ):
            raise ValueError(f"invalid business profile {cik}")
        date.fromisoformat(item["filed"])
        result[cik] = item
    return result


def industry_observation(row, day, labels, prior):
    """Only names whose unique symbol, exchange, market cap and close were
    matched by cross_check can carry a feed label. Never backdate an update.
    """
    name = company_key(row.get("name"))
    if not name or row.get("wait") in {"identity", "scale"}:
        return
    current = labels.get(row["t"])
    feed = taxonomy()[2]
    if current:
        key, label = current
        if key == name and label in feed:
            return dict(id=feed[label], date=str(day))
        return
    saved = prior.get("business", {}).get("feed", {})
    if (
        saved.get("id") in feed.values()
        and recent(saved.get("date"), day, LABEL_DAYS)
        and prior.get("cik") == row["cik"]
        and prior.get("sic") == row["sic"]
        and company_key(prior.get("name")) == name
    ):
        return saved


def profile(row, day):
    item = profiles().get(row["cik"])
    if (
        item
        and item["ticker"] == row["t"]
        and item["sic"] == row["sic"]
        and company_key(item["issuer"]) == company_key(row.get("name"))
        and recent(item["filed"], day, PROFILE_DAYS)
        and (not row.get("filed") or row["filed"] >= item["filed"])
        and (row.get("filed") != item["filed"] or row.get("acc") == item["accession"])
    ):
        return item


def allocation(lines):
    """Only one complete, reconciled filing axis. No residual split or customer inference."""
    if not 2 <= len(lines) <= 12:
        return {}
    weights, seen = Counter(), set()
    total = 0
    for line in lines:
        label, weight = line.get("name"), line.get("weight")
        if not isinstance(label, str) or not finite(weight) or not 0 <= weight <= 100:
            return {}
        name = " ".join(label.split()).casefold()
        if not name or name in seen:
            return {}
        seen.add(name)
        total += weight
        if weight and (ident := PRODUCTS.get(name)):
            weights[ident] += weight
    if abs(total - 100) > 0.01:
        return {}
    return {k: round(min(100, v), 3) for k, v in weights.most_common()}


def classify(row, day, *, feed=None, historical=False):
    catalog, sic, _ = taxonomy()
    primary = sic.get(row["sic"], "unresolved")
    source = "sic" if primary not in INACTIVE else "hold"
    result = {}
    related = []
    if not historical and primary != "excluded":
        if feed:
            result["feed"] = feed
            # US SIC 6199 covers both lenders and miners. A generic Capital
            # Markets tag is insufficient. Don't assign a REIT to a normal firm.
            if (row["sic"] != "6199" or feed["id"] == "excluded") and (
                row.get("family") != "reit" or feed["id"].startswith("reit")
            ):
                primary, source = feed["id"], "feed"
        if primary != "excluded":
            if item := profile(row, day):
                primary, source = item["primary"], "profile"
                related.extend(item["related"].split())
                result["profile"] = dict(acc=item["accession"], filed=item["filed"])
            if mix := business_products.evidence(row, day):
                result["mix"] = mix
            if mix and (weights := allocation(mix["lines"])):
                result["weights"] = weights
                for part in mix["lines"]:
                    code = PRODUCTS.get(" ".join(part["name"].split()).casefold())
                    if code in weights:
                        part["line"] = code
                lead = next(iter(weights))
                if weights[lead] > 50:
                    primary, source = lead, "revenue"
                related.extend(weights)
    if primary not in catalog:
        raise ValueError("invalid business line")
    result.update(id=primary, source=source if primary not in INACTIVE else "hold")
    if others := list(dict.fromkeys(k for k in related if k != primary)):
        result["related"] = others
    return result
