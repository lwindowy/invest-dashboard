"""Connect ten investment themes to dated company disclosures and follow-up sales.

Read-only. Keep signed commitments, estimates, measured use and reported
revenue distinct. A theme is a research list, not a representative index.
"""
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import median

import contract_demand
from management_guidance import exhibit_text
import research_profiles
from review_prices import positive, recent

SOURCES = json.loads((Path(__file__).resolve().parents[1]/"config/sector_demand.json").read_text(encoding="utf-8"))


def contains(source, text):
    body = " ".join(text.split()).lower()
    return bool(source["anchors"]) and all(s.lower() in body for s in source["anchors"])


def verify(folder, statements):
    """Offline audit of every dated anchor. Fail closed on an incomplete source set."""
    import filing_library
    total = 0
    for group in SOURCES.values():
        for source in group["items"]:
            t = source["t"]
            company = statements.get("companies", {}).get(t) or {}
            release = company.get("release") or {}
            if release.get("acc") == source["acc"] and company.get("cik") == source["cik"]:
                release = dict(release, filed=release["date"])
            else:
                path = folder / (t + ".tar.gz")
                if not path.exists():
                    path = folder / (str(source["cik"]) + ".tar.gz")
                release = next((x for x in filing_library.exhibits(path, extra=True)
                                if x["acc"] == source["acc"] and x["cik"] == source["cik"]), {})
            if (release.get("url") != source["url"] or source["issued"] != release.get("filed")
                    or not contains(source, exhibit_text(release))):
                raise ValueError(f'공시 근거 불일치 {t} {source["issued"]}')
            total += 1
    return total


def item(source, row, company, today):
    cik, issued, end = (source[k] for k in ("cik", "issued", "end"))
    if (not recent(issued, today, 210) or not recent(end, date.fromisoformat(issued), 95)
            or row and (row["cik"] != cik or row.get("scopeConflict"))
            or company and company.get("cik") != cik):
        return
    prefix = f'https://www.sec.gov/Archives/edgar/data/{cik}/{source["acc"].replace("-", "")}/'
    if not re.fullmatch(re.escape(prefix)+r"[A-Za-z0-9_.-]+\.html?", source["url"]):
        return
    release = (company or {}).get("release") or {}
    if release.get("acc") == source["acc"] and (release.get("url") != source["url"]
            or release.get("date") != issued or not contains(source, exhibit_text(release))):
        return
    out = {k: source[k] for k in ("t", "cik", "issued", "end", "url", "metrics", "note")}
    out["available"] = bool(row)
    newer = (row and row["end"] > end) or issued < (release.get("date") or "") <= str(today)
    out["archived"] = bool(newer or not recent(issued, today, 120))
    if row and 75 <= contract_demand.gap(row["end"], end) <= 105 and row["end"] > issued:
        if row.get("acc") and positive(row.get("base")) and recent(row["end"], today, 150):
            out["next"] = dict(end=row["end"], growth=row["growth"], acc=row["acc"])
    return out


def breadth(members):
    """Only compare paired observations. Do not treat absent figures as zeros."""
    usable = [r for r in members if not r.get("scopeConflict") and r.get("base", 0) >= 1e7]
    paired = [r for r in usable if r.get("demand")]
    result = dict(total=len(members), n=len(usable), advances=len(paired))
    if len(usable) >= 5:
        result.update(growing=sum(x["growth"] > 0 for x in usable),
                      growth=round(median(x["growth"] for x in usable), 2),
                      start=min(x["end"] for x in usable), end=max(x["end"] for x in usable))
    if len(paired) >= 5:
        result.update(ahead=sum(x["demand"]["gap"] > 0 for x in paired),
                      gap=round(median(x["demand"]["gap"] for x in paired), 2))
    return result


def build(data, scan, statements, today):
    themes = data.get("sectors") or []
    unique = Counter(r["t"] for r in scan.get("rows", []))
    rows = {r["t"]: r for r in scan.get("rows", []) if unique[r["t"]] == 1}
    output = {}
    for topic in themes:
        name, pool = topic["name"], set(topic.get("pool", []))
        if name not in SOURCES:
            continue
        group = SOURCES[name]
        points = []
        for source in group["items"]:
            t = source["t"]
            if t not in pool or unique[t] > 1:
                continue
            result = item(source, rows.get(t), (statements.get("companies") or {}).get(t), today)
            if result:
                points.append(result)
        members = [r for t, r in rows.items() if t in pool and recent(r.get("end"), today, 150)]
        output[name] = dict(question=group["question"], test=group["test"], stop=group["stop"],
                            items=points, breadth=breadth(members), pool=len(pool))
    cloud = research_profiles.spending(data.get("capex"), today)
    if cloud and all(positive(x.get("before")) and positive(x.get("now")) for x in cloud["rows"]):
        total = sum(x["now"] for x in cloud["rows"])
        base = sum(x["before"] for x in cloud["rows"])
        cloud.update(total=total, base=base, growth=round(100*(total/base-1), 2))
        for x in cloud["rows"]:
            x.update(growth=round(100*(x["now"]/x["before"]-1), 2))
    return dict(day=str(today), groups=output, cloud=cloud)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--verify", type=Path, help="audit against a local filing library")
    args = parser.parse_args()

    def load(name):
        return json.loads((args.folder / (name+".json")).read_text(encoding="utf-8"))

    dashboard = load("dashboard")
    if args.verify:
        print(verify(args.verify, load("financials")), "verified sources")
    scan = load("industry-scan")
    if dashboard["generated_at"] != scan["generated_at"]:
        raise ValueError("snapshot mismatch")
    report = build(dashboard, scan, load("financials"), date.fromisoformat(dashboard["reviewDay"]))
    dashboard["sectorDemand"] = report
    print(len(report["groups"]), "themes", sum(len(g["items"]) for g in report["groups"].values()), "observations")
    path = args.folder / "dashboard.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dashboard, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
