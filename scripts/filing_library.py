"""Offline reader of EDGAR filing exhibits and XBRL instances.

Input is a directory of <ticker>.tar.gz or <cik>.tar.gz assets from
https://github.com/loosygoosie/sec-dataset/releases/tag/library (2026-09-26).
The website never processes XML or loads this archive. Never extract paths,
execute archive code, or publish document text.
"""
import argparse
import csv
import gzip
import hashlib
import json
import re
import tarfile
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from lxml import etree

NS = "{http://www.xbrl.org/2003/instance}"
RPO = "RevenueRemainingPerformanceObligation"
REVENUE = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues")
ACC = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
FILE = re.compile(r"[A-Za-z0-9_.-]+\.html?")
CONFIG = Path(__file__).resolve().parents[1] / "config"


def verify_sources(folder, catalog):
    """Verify a reproducible input directory before regenerating the historical study."""
    assets = set(folder.glob("*.tar.gz"))
    count = 0
    with catalog.open(encoding="utf-8") as source:
        for entry in csv.DictReader(source):
            t, cik = entry["ticker"], entry["cik"]
            if not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,9}", t) or not re.fullmatch(r"[0-9]{1,10}", cik):
                raise ValueError("invalid archive name")
            choices = {folder / f"{k}.tar.gz" for k in (t, cik)} & assets
            if len(choices) != 1:
                raise ValueError(f"{t}: missing or ambiguous archive")
            z = choices.pop()
            if z.stat().st_size != int(entry["bytes"]) or hashlib.sha256(z.read_bytes()).hexdigest() != entry["sha256"]:
                raise ValueError(f"{t}: content differs from catalog")
            assets.remove(z)
            count += 1
    if assets or not count:
        raise ValueError("archive set differs from catalog")
    return count


def documents(archive, kinds, max_bytes=256_000_000):
    seen = set()
    total = 0
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            if not member.isfile() or member.size > 12_000_000:
                continue
            path = member.name
            if not re.fullmatch(r"[0-9]+/(?:manifest\.json|xbrl/[0-9-]+\.xml\.gz|[A-Za-z0-9_.-]+\.txt\.gz)", path):
                continue
            if not any(path.endswith(k) for k in kinds):
                continue
            if path in seen:
                raise ValueError("duplicate archive path")
            seen.add(path)
            with tar.extractfile(member) as f:
                if path.endswith(".gz"):
                    with gzip.GzipFile(fileobj=f) as reader:
                        body = reader.read(32_000_001)
                else:
                    body = f.read()
            total += len(body)
            if len(body) > 32_000_000 or total > max_bytes:
                raise ValueError("document exceeds size limit")
            yield path, body


def manifest(path, body):
    m = json.loads(body)
    if (not str(m["cik"]).isdigit() or int(m["cik"]) != int(path.split("/")[0])
            or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,9}", m["ticker"])):
        raise ValueError("issuer mismatch")
    return m


def exhibits(archive, extra=False):
    """Yield text in memory, with links rooted at the original SEC accession."""
    suffixes = ["manifest.json", "_EX991.txt.gz"] + (["_10Q.txt.gz", "_10K.txt.gz"] if extra else [])
    docs = dict(documents(archive, suffixes))
    path, body = next((k, v) for k, v in docs.items() if k.endswith("/manifest.json"))
    m = manifest(path, body)
    cik = int(m["cik"])
    for f in m["filings"]:
        acc = f["acc"]
        if not ACC.fullmatch(acc) or f["form"] not in ("8-K", "10-Q", "10-K"):
            continue
        kind = "EX-99.1" if f["form"] == "8-K" else f["form"]
        wanted = [x for x in f["files"] if x["type"] == kind and FILE.fullmatch(x["name"])]
        if len(wanted) != 1:
            continue
        if not wanted[0]["file"].startswith(f'{acc}_{f["filed"]}_'):
            raise ValueError("accession or exhibit date mismatch")
        name = wanted[0]["name"]
        raw = docs.get(f'{cik}/{wanted[0]["file"]}')
        if raw:
            url = f'https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace("-", "")}/{name}'
            yield dict(t=m["ticker"], cik=cik, acc=acc, filed=f["filed"], date=f.get("report"),
                       form=f["form"], url=url, text=" ".join(raw.decode("utf-8").split()))


def exact_amount(observations):
    """An MD&A amount may be rounded more coarsely than the statement.

    Resolve different amounts only when one is strictly more precise and all
    other observations reproduce exactly at their own declared XBRL decimals.
    """
    if not observations:
        return None
    amounts = {value for value, _, _ in observations}
    if len(amounts) == 1:
        return next(iter(amounts))
    if len({ref for _, _, ref in observations}) > 1:
        return None
    if any(not re.fullmatch(r"-?[0-9]{1,2}", scale or "") or not -16 <= int(scale) <= 9
           for _, scale, _ in observations):
        return None
    precise = max(int(scale) for _, scale, _ in observations)
    candidates = {v for v, scale, _ in observations if int(scale) == precise}
    if len(candidates) != 1:
        return None
    value = candidates.pop()
    if all(Decimal(value).quantize(Decimal(1).scaleb(-int(scale)), rounding=ROUND_HALF_UP) == amount
           for amount, scale, _ in observations):
        return value
    return None


def instance(raw, cik, filing, cumulative=False, balances=()):
    """Only consolidated, single-unit USD and the exact end of this report."""
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True, huge_tree=False)
    root = etree.fromstring(raw, parser)
    if root.tag != NS+"xbrl" or root.getroottree().docinfo.doctype:
        raise ValueError("invalid instance")
    end = date.fromisoformat(filing["report"])
    units, spans, starts = set(), {}, {}
    for unit in root.iterfind(NS+"unit"):
        if len(unit) == 1 and unit[0].tag == NS+"measure" and unit[0].text == "iso4217:USD":
            if unit.nsmap.get("iso4217") == "http://www.xbrl.org/2003/iso4217":
                units.add(unit.get("id"))
    for c in root.iterfind(NS+"context"):
        issuer = c.findtext(NS+"entity/"+NS+"identifier") or ""
        if (not issuer.isdigit() or int(issuer) != cik or c.find(NS+"entity/"+NS+"segment") is not None
                or c.find(NS+"scenario") is not None):
            continue
        if c.findtext(NS+"period/"+NS+"instant") == str(end):
            spans[c.get("id")] = "instant"
        elif closing := c.findtext(NS+"period/"+NS+"endDate"):
            start = date.fromisoformat(c.findtext(NS+"period/"+NS+"startDate"))
            finish = date.fromisoformat(closing)
            days = (finish-start).days+1
            if finish != end:
                if 355 <= (end-finish).days <= 375 and 75 <= days <= 105:
                    spans[c.get("id")] = "prior"
                continue
            spans[c.get("id")] = "other"
            if 75 <= days <= 105:
                spans[c.get("id")] = "quarter"
            elif 260 <= days <= 285:
                spans[c.get("id")] = "nine"
            elif 355 <= days <= 375:
                spans[c.get("id")] = "year"
            if spans[c.get("id")] in ("year", "nine"):
                starts[c.get("id")] = str(start)
    values = defaultdict(set)
    headers = defaultdict(set)
    for x in root:
        if not isinstance(x.tag, str) or not x.text or x.get("contextRef") not in spans:
            continue
        name = etree.QName(x)
        tag, ns = name.localname, name.namespace or ""
        if ns.startswith("http://xbrl.sec.gov/dei/") and tag in ("DocumentPeriodEndDate", "DocumentType"):
            headers[tag].add(x.text)
        if (not ns.startswith("http://fasb.org/us-gaap/") or (tag not in (*REVENUE, RPO) and tag not in balances)
                or x.get("unitRef") not in units):
            continue
        try:
            amount = Decimal(x.text)
        except InvalidOperation:
            continue
        if amount.is_finite() and abs(amount) <= 10**16 and amount == int(amount):
            ref = x.get("contextRef")
            values[spans[ref], tag].add((int(amount), x.get("decimals"), ref))
    if headers["DocumentPeriodEndDate"] != {str(end)} or headers["DocumentType"] != {filing["form"]}:
        return {}

    def single(span, tags):
        found = [(tag, exact_amount(values[span, tag])) for tag in tags if values[span, tag]]
        if len(found) == 1 and found[0][1] is not None and found[0][1] >= 0:
            return found[0]

    row = dict(end=str(end), filed=filing["filed"], acc=filing["acc"])
    if amount := single("instant", (RPO,)):
        row["rpo"] = amount[1]
    if balances:
        row["balances"] = {tag: v[1] for tag in balances if (v := single("instant",(tag,)))}
        row["form"] = filing["form"]
    for key in ("quarter", "prior"):
        if result := single(key, REVENUE):
            row[key] = [REVENUE.index(result[0]), result[1]]
    if cumulative:
        for key in ("year", "nine"):
            start = {v for k,v in starts.items() if spans[k] == key}
            if len(start) == 1 and (result := single(key, REVENUE)):
                row[key] = [REVENUE.index(result[0]), result[1], start.pop()]
    return row


def series(archive, cumulative=False, balances=()):
    """The catalog puts its manifest before the instances. Decode one instance at a time."""
    m, eligible = None, {}
    filings = []
    for path, body in documents(archive, ["manifest.json", ".xml.gz"], max_bytes=512_000_000):
        if path.endswith("/manifest.json"):
            if m is not None:
                raise ValueError("multiple manifests")
            m = manifest(path, body)
            cik = int(m["cik"])
            for f in m["filings"]:
                if f["form"] not in ("10-Q", "10-K") or not ACC.fullmatch(f["acc"]):
                    continue
                if not 0 <= (date.fromisoformat(f["filed"])-date.fromisoformat(f["report"])).days <= 150:
                    continue
                key = f'{cik}/xbrl/{f["acc"]}.xml.gz'
                if key in eligible:
                    raise ValueError("duplicate report")
                eligible[key] = f
            continue
        if m is None:
            raise ValueError("instance before manifest")
        if path in eligible and (row := instance(body, cik, eligible[path], cumulative, balances)):
            filings.append(row)
    if m is None:
        raise ValueError("missing manifest")
    return m["ticker"], dict(cik=cik, rows=sorted(filings, key=lambda x: x["end"]))


def build(folder, output):
    results = {}
    for z in sorted(folder.glob("*.tar.gz")):
        ticker, data = series(z)
        if ticker in results:
            raise ValueError("duplicate issuer")
        if any("rpo" in r for r in data["rows"]):
            results[ticker] = data
    print(len(results), "issuers with RPO", sum(len(c["rows"]) for c in results.values()), "reports")
    lines = [f'"{t}":'+json.dumps(d, separators=(",", ":")) for t, d in sorted(results.items())]
    output.write_text("{\n"+",\n".join(lines)+"\n}\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--catalog", type=Path, help="verify inputs against docs/filing-sources.csv")
    parser.add_argument("--output", type=Path, default=CONFIG / "performance_obligations.json")
    args = parser.parse_args()
    if args.catalog:
        print(verify_sources(args.folder, args.catalog), "verified archives", flush=True)
    build(args.folder, args.output)
