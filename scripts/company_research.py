"""Issuer-specific evidence for the wider screen. Never a substitute for current filing checks."""
import datetime as dt
import json
import re
from pathlib import Path
from statistics import median

import emerging
import industry_track
import research_drivers
import research_equity
import research_filings
from review_prices import finite, positive, recent

BASE = Path(__file__).resolve().parents[1]
ACCN = re.compile(r"\d{10}-\d{2}-\d{6}")
CLOUD = {"IREN": 1878848, "CRWV": 1769628, "NBIS": 1513845}
ANNUAL = ("revenue", "op_income", "net_income", "ocf", "capex", "sbc", "buyback",
          "shares_diluted", "dividends", "roic_pct", "cash", "debt")
QUARTER = ("revenue", "op_income", "gross_profit", "net_income", "ocf", "capex",
           "sbc", "shares_diluted", "cash", "debt", "net_cash", "current_assets",
           "current_liabilities", "total_liabilities", "total_assets", "equity", "receivables",
           "inventory", "dna", "interest", "rnd", "ppe")


def ratio(a, b, factor=100):
    return round(factor * a / b, 3) if finite(a) and positive(b) else None


def change(a, b):
    return round(100 * (a / b - 1), 3) if finite(a) and positive(b) else None


def day(s):
    return dt.date.fromisoformat(s)


def delta(end, start):
    try:
        return (day(end) - day(start)).days
    except (TypeError, ValueError):
        return -1


def flow(r):
    if finite(r.get("ocf")) and finite(r.get("capex")) and r["capex"] >= 0:
        return r["ocf"] - r["capex"]


def columns(r, keys):
    return {k: r[k] for k in keys if finite(r.get(k))}


def annuals(rows, today):
    """Use only three full consecutive years from the same issuer."""
    if not industry_track.evaluate(rows, today):
        return []
    out = []
    for r in rows[-3:]:
        v = dict(end=r["end"], **columns(r, ANNUAL))
        v["fcf"] = flow(v)
        if ACCN.fullmatch(str(r.get("acc", ""))):
            v.update(acc=r["acc"], filed=r.get("filed"))
        if positive(r.get("revenue")):
            v.update(opMargin=ratio(r.get("op_income"), r["revenue"]), intensity=ratio(r.get("capex"), r["revenue"]),
                     sbcPct=ratio(r.get("sbc"), r["revenue"]))
        if finite(v.get("fcf")) and finite(r.get("sbc")):
            v["afterSbc"] = v["fcf"] - r["sbc"]
        out.append(v)
    return out


def margin_sensitivity(years, ttm, cap, end):
    """Hold trailing revenue and market cap fixed. No interpolation or selection effects."""
    if (len(years) != 3 or not positive(cap) or not positive(ttm.get("revenue"))
            or not 0 <= delta(end, years[-1]["end"]) <= 380
            or not all(350 <= delta(b["end"], a["end"]) <= 380 for a, b in zip(years, years[1:]))
            or any(not positive(x.get("revenue")) or not all(finite(x.get(k)) for k in ("net_income", "fcf"))
                   for x in years)):
        return {}
    total = sum(x["revenue"] for x in years)
    net, cash = (sum(x[key] for x in years) / total for key in ("net_income", "fcf"))
    return dict(netMargin=round(net * 100, 3), fcfMargin=round(cash * 100, 3),
                pe=ratio(cap, ttm["revenue"] * net, 1), cashYield=ratio(ttm["revenue"] * cash, cap))


def balance(amount):
    """Only combine comparable maturities. Never treat a missing debt tag as debt free."""
    out = {}
    for short, long in (("LongTermDebtAndFinanceLeaseObligationsCurrent",
                          "LongTermDebtAndFinanceLeaseObligationsNoncurrent"),
                        ("LongTermDebtCurrent", "LongTermDebtNoncurrent")):
        due, rest = amount(short), amount(long)
        if all(finite(x) and x >= 0 for x in (due, rest)):
            out.update(debt=due + rest, due=due, debtBasis="장기 금융부채 · 금융리스 포함"
                       if "Lease" in short else "장기차입금 · 유동분 포함")
            break
    for key, tag in (("currentAssets", "AssetsCurrent"), ("currentLiabilities", "LiabilitiesCurrent"),
                     ("receivables", "AccountsReceivableNetCurrent"), ("inventory", "InventoryNet"),
                     ("investments", "ShortTermInvestments"), ("assets", "Assets")):
        n = amount(tag)
        if finite(n) and n >= 0:
            out[key] = n
    return out


def quarters_from_facts(gaap, row, today):
    """Freeze dated standalone 10-Q comparisons. Do not combine YTD and standalone amounts."""
    keys = {"revenue": row.get("tag"), "op_income": "OperatingIncomeLoss", "gross_profit": "GrossProfit",
            "net_income": "NetIncomeLoss", "sbc": "ShareBasedCompensation",
            "shares": "WeightedAverageNumberOfSharesOutstandingBasic",
            "shares_diluted": "WeightedAverageNumberOfDilutedSharesOutstanding"}
    periods = {}
    for field, tag in keys.items():
        unit = "shares" if field.startswith("shares") else "USD"
        for x in gaap.get(tag, {}).get("units", {}).get(unit, []):
            end, acc, filed = (x.get(k) for k in ("end", "accn", "filed"))
            if (x.get("form") not in ("10-Q", "10-Q/A", "10-K", "10-K/A") or not finite(x.get("val"))
                    or not ACCN.fullmatch(str(acc)) or not recent(filed, today, 1100)
                    or not 0 <= delta(row["end"], end) <= 770 or not 0 <= delta(filed, end) <= 150
                    or not 79 <= delta(end, x.get("start")) <= 101
                    or (end == row["end"] and acc != row["acc"])):
                continue
            group = periods.setdefault((end, filed, acc, x["start"]), {})
            group.setdefault(field, set()).add(x["val"])
    by_period = {}
    for (end, filed, acc, start), fields in sorted(periods.items()):
        nums = {k: next(iter(vals)) for k, vals in fields.items() if len(vals) == 1}
        if not positive(nums.get("revenue")) or not finite(nums.get("op_income")):
            continue
        if end == row["end"] and (nums["revenue"] != row["sales"] or nums["op_income"] != row.get("op")):
            continue
        by_period[end] = dict(start=start, end=end, filed=filed, acc=acc, **nums)
    return list(by_period.values())[-9:]


def operating(company, row, today):
    qs = [r for r in company.get("quarterly", []) if 0 <= delta(row["end"], r.get("end")) <= 1130
          and 79 <= delta(r.get("end"), r.get("start")) <= 101 and positive(r.get("revenue"))]
    if not qs or qs[-1]["end"] != row["end"] or qs[-1]["revenue"] != row["sales"]:
        return {}
    if len({r["end"] for r in qs}) != len(qs) or any(qs[i-1]["end"] >= qs[i]["end"] for i in range(1, len(qs))):
        return {}
    if finite(row.get("op")) and qs[-1].get("op_income") != row["op"]:
        return {}
    basic = {s["end"]: s["shares"] for s in company.get("shares_basic_q", []) if positive(s.get("shares"))}
    trend = []
    for q in qs:
        prev = [p for p in qs if abs(delta(q["end"], p["end"]) - 365) <= 10]
        prev = prev[0] if len(prev) == 1 else {}
        basic_now = basic.get(q["end"])
        basic_before = basic.get(prev.get("end"))
        r = dict(end=q["end"], revenue=q["revenue"], yoy=change(q["revenue"], prev.get("revenue")),
                 margin=ratio(q.get("op_income"), q["revenue"]), fcf=flow(q),
                 gross=ratio(q.get("gross_profit"), q["revenue"]), dilution=change(basic_now, basic_before))
        if q.get("acc"):
            r.update(acc=q["acc"], filed=q.get("filed"))
        if positive(basic_now) and positive(basic_before) and prev:
            r["perShare"] = change(q["revenue"] / basic_now, prev["revenue"] / basic_before)
        trend.append(r)
    latest = qs[-1]
    current = columns(latest, QUARTER)
    current.update(liquidity=ratio(current.get("current_assets"), current.get("current_liabilities"), 1),
                   cashCover=ratio(current.get("cash"), current.get("current_liabilities"), 1),
                   liabilitiesPct=ratio(current.get("total_liabilities"), current.get("total_assets")),
                   fcf=flow(current), sbcPct=ratio(current.get("sbc"), current.get("revenue")),
                   dilution=trend[-1]["dilution"], perShare=trend[-1].get("perShare"))
    if positive(basic.get(row["end"])):
        current["shares"] = basic[row["end"]]
    if positive(current.get("shares_diluted")) and positive(current.get("shares")):
        current["overhang"] = change(current["shares_diluted"], current["shares"])
    prev = next((p for p in reversed(qs) if abs(delta(row["end"], p["end"]) - 365) <= 10), {})
    for k in ("inventory", "receivables", "shares_diluted"):
        current[k + "Growth"] = change(current.get(k), prev.get(k))
    # Consecutive means four real quarters. A missing Q4 breaks the streak.
    streak, up = 0, 0
    for i in range(len(qs)-1, -1, -1):
        if i < len(qs)-1 and delta(qs[i+1]["start"], qs[i]["end"]) != 1:
            break
        if not finite(trend[i].get("yoy")):
            break
        if trend[i]["yoy"] >= 10 and streak == up:
            streak += 1
        up += 1
    result = dict(trend=trend[-8:], current=current, streak=streak, known=up)
    if (positive(current.get("revenue")) and positive(prev.get("revenue"))
            and finite(current.get("gross_profit")) and finite(prev.get("gross_profit"))):
        current["grossChange"] = round(100 * (current["gross_profit"] / current["revenue"]
                                               - prev["gross_profit"] / prev["revenue"]), 2)
    fiscal = [v for v in (company.get("annual") or []) if 79 <= delta(row["end"], v.get("end")) <= 285]
    if len(fiscal) == 1:
        start = fiscal[0]["end"]
        slice_ = [q for q in qs if q["end"] > start]
        if (1 <= len(slice_) <= 3 and delta(slice_[0]["start"], start) == 1
                and all(delta(b["start"], a["end"]) == 1 for a, b in zip(slice_, slice_[1:]))):
            ytd = {k: sum(q[k] for q in slice_) for k in ("revenue", "net_income", "ocf", "capex", "sbc")
                   if all(finite(q.get(k)) for q in slice_)}
            ytd.update(fcf=flow(ytd), sbcPct=ratio(ytd.get("sbc"), ytd.get("revenue")),
                       conversion=ratio(ytd.get("ocf"), ytd.get("net_income")), start=slice_[0]["start"])
            result["ytd"] = ytd
    last = qs[-4:]
    if len(last) == 4 and all(delta(b["start"], a["end"]) == 1 for a, b in zip(last, last[1:])):
        ttm = {k: sum(q[k] for q in last) for k in ("revenue", "op_income", "net_income", "ocf", "capex", "sbc")
               if all(finite(q.get(k)) for q in last)}
        ttm["fcf"] = flow(ttm)
        ttm.update(margin=ratio(ttm.get("op_income"), ttm.get("revenue")),
                   netMargin=ratio(ttm.get("net_income"), ttm.get("revenue")))
        if finite(ttm["fcf"]) and finite(ttm.get("sbc")):
            ttm["afterSbc"] = ttm["fcf"] - ttm["sbc"]
        result["ttm"] = ttm
    return result


PAY = json.loads((BASE / "config/compensation_facts.json").read_text(encoding="utf-8"))
RECEIPTS = json.loads((BASE / "config/industry_filings.json").read_text(encoding="utf-8"))
EVENTS_ASOF = RECEIPTS["generated"]
EVENTS = {r["cik"]: r for r in RECEIPTS["rows"]}


TRADE_FILE = json.loads((BASE / "config/industry_trades.json").read_text(encoding="utf-8"))
TRADE_DAY = TRADE_FILE["asof"]
TRADE_ROWS = {r["cik"]: r for r in TRADE_FILE["rows"]}


def transaction_examples(row, today):
    entry = TRADE_ROWS.get(row["cik"])
    if (not entry or entry["acc"] != row.get("acc") or entry["t"] != row["t"]
            or not recent(TRADE_DAY, today, 90)):
        return []
    return [x for x in entry["examples"] if recent(x.get("date"), today, 90)
            and x["date"] <= x["filed"] <= TRADE_DAY and ACCN.fullmatch(x["acc"])
            and x["code"] in ("P", "S") and positive(x["shares"]) and positive(x["value"])]


def receipts(row, today, board):
    """Only referenced positive events. No event in a mirror never means a clean result."""
    entry = EVENTS.get(row["cik"])
    if (not entry or entry["acc"] != row["acc"] or not recent(EVENTS_ASOF, today, 90)
            or not row["end"] <= entry["filed"] <= EVENTS_ASOF):
        return []
    seen = {x["acc"]: set(x["codes"]) for x in board.get("events", []) if x.get("acc") and x.get("codes")}
    result = []
    for filed, acc, form, codes in entry["events"]:
        codes = [c for c in codes if c not in seen.get(acc, ())]
        if not codes or not recent(filed, today, 90) or filed > EVENTS_ASOF or not ACCN.fullmatch(acc):
            continue
        result.append(dict(date=filed, acc=acc, form=form, codes=codes,
                           names=[research_filings.ITEMS[c] for c in codes]))
    return result


def compensation(facts, today):
    """A CEO's summary-table award differs from remeasured Item 402(v) compensation."""
    by_report = {}
    for field, tag in (("total", "PeoTotalCompAmt"), ("adjusted", "PeoActuallyPaidCompAmt")):
        for x in facts.get("ecd", {}).get(tag, {}).get("units", {}).get("USD", []):
            end, filed, acc = (x.get(k) for k in ("end", "filed", "accn"))
            if (x.get("form") not in ("DEF 14A", "DEF 14A/A") or not finite(x.get("val"))
                    or not recent(filed, today, 450) or not ACCN.fullmatch(str(acc))
                    or not 0 <= delta(filed, end) <= 365 or not 350 <= delta(end, x.get("start")) <= 380):
                continue
            by_report.setdefault((end, filed, acc), {}).setdefault(field, set()).add(x["val"])
    if by_report:
        end, filed, acc = max(by_report)
        data = by_report[end, filed, acc]
        if len(data.get("total", [])) == 1 and len(data.get("adjusted", [])) == 1:
            return dict(end=end, filed=filed, acc=acc, total=next(iter(data["total"])),
                        adjusted=next(iter(data["adjusted"])), direct=True)
    return None


def archived_proxy(row, today):
    """Company and quarterly filing must match. Never promote this link into live governance."""
    entry = EVENTS.get(row["cik"])
    if (not entry or entry.get("acc") != row["acc"] or not recent(EVENTS_ASOF, today, 90)
            or not row["end"] <= entry["filed"] <= EVENTS_ASOF):
        return
    doc = entry.get("proxy") or {}
    if (doc.get("form") in ("DEF 14A", "DEF 14A/A") and ACCN.fullmatch(str(doc.get("acc")))
            and recent(doc.get("date"), today, 450) and doc["date"] <= EVENTS_ASOF):
        return doc


def governance(data, row, board, extra, today):
    t = row["t"]
    cik = row["cik"]
    result = {}
    proxy = board.get("proxy") or {}
    if events := receipts(row, today, board):
        result.update(events=events, eventsAsOf=EVENTS_ASOF)
    archived = archived_proxy(row, today)
    newest = max((proxy, archived or {}), key=lambda x: (x.get("date", ""), x.get("form", "")))
    pay = extra.get("pay") or PAY.get(str(cik))
    if (pay and recent(pay.get("filed"), today, 450) and pay["filed"] >= newest.get("date", "")
            and (pay["filed"] != newest.get("date") or newest.get("acc", pay.get("acc")) == pay.get("acc"))
            and ACCN.fullmatch(str(pay.get("acc"))) and finite(pay.get("total")) and finite(pay.get("adjusted"))):
        result["pay"] = pay
    elif archived and not proxy:
        result["proxyReceipt"] = archived
    filings = data.get("sec") or {}
    co = filings.get("companies", {}).get(t) or {}
    details = {}
    if (board.get("amended") or (co.get("cik") == cik and co.get("form4_amended")
                                 and recent(filings.get("fetched"), today, 90))):
        result["amended"] = True
        return result
    if co.get("cik") == cik and recent(filings.get("fetched"), today, 30):
        docs = co.get("insider", [])
        fetched = filings["fetched"]
    else:
        seen_docs = (data.get("industryCache") or {}).get("transactions", {}).get(t, {})
        if examples := transaction_examples(row, today):
            result.update(tradeExamples=examples, tradeDay=TRADE_DAY)
        if (board.get("cik") != cik or seen_docs.get("cik") != cik or not board.get("forms")
                or not recent(board.get("eventDate"), today, 7) or not recent(seen_docs.get("checked"), today, 90)):
            return result
        reports = seen_docs.get("reports", {})
        form_dates = {f["accessionNumber"]: f["filingDate"] for f in board["forms"]
                    if f["accessionNumber"] in reports and recent(f["filingDate"], today, 90)}
        if not form_dates:
            return result
        docs = [x for acc, submitted in form_dates.items() for x in reports[acc]
                if x.get("acc") == acc and x.get("filed") == submitted]
        # Never aggregate an archive with live filings, even for different days.
        result.pop("tradeExamples", None)
        result.pop("tradeDay", None)
        fetched = max(board["eventDate"], seen_docs["checked"])
        details = dict(examined=len(form_dates), available=board["formCount"])
    seen, trades = set(), []
    for x in docs:
        if (x.get("code") not in ("P", "S") or not recent(x.get("date"), today, 90)
                or not recent(x.get("filed"), today, 90) or x["filed"] < x["date"]
                or x["filed"] > fetched or not ACCN.fullmatch(str(x.get("acc")))):
            continue
        key = tuple(x.get(k) for k in ("date", "acc", "owner", "code", "after", "price", "shares"))
        if key in seen:
            continue
        seen.add(key)
        trades.append({k: x.get(k) for k in ("date", "filed", "owner", "role", "code", "value", "planned", "acc")})
    trades.sort(key=lambda x: x["date"], reverse=True)
    result["insiders"] = dict(fetched=fetched, partial=True, trades=trades[:8], **details)
    for key, code, planned in (("buys", "P", None), ("plannedSales", "S", True), ("otherSales", "S", False)):
        group = [x for x in trades if x["code"] == code and (planned is None or (x.get("planned") is True) == planned)]
        result["insiders"][key] = dict(count=len(group), persons=len({x["owner"] for x in group if x["owner"]}),
                                      value=sum(x["value"] for x in group)
                                      if group and all(finite(x.get("value")) for x in group) else None)
    return result


def mix(row, thesis, today):
    """Track disclosed revenue mix only. Never substitute goals, backlog or ARR for booked revenue."""
    parts = thesis.get("segments") or {}
    columns = parts.get("series") or []
    periods = parts.get("rows") or []
    refs = thesis.get("sources") or []
    if (parts.get("label") != "분기 매출 구성" or len(columns) < 2 or len(periods) < 2
            or parts.get("unit") != "백만 달러"):
        return None
    def period(p):
        return f"{p.year % 100:02}.{p.month:02}"
    end = day(row["end"])
    labels = {p.get("q"): p for p in periods}
    year = labels.get(f"{(end.year - 1) % 100:02}.{end.month:02}")
    now = labels.get(period(end))
    if not year or not now or len(labels) != len(periods):
        return None
    data = []
    for r, total in ((year, row["base"]), (now, row["sales"])):
        if not r.get("src") or not positive(total):
            return None
        if any(type(i) is not int or i < 1 or i > len(refs) or not recent(refs[i-1].get("date"), today, 800)
               or not str(refs[i-1].get("url")).startswith(f'https://www.sec.gov/Archives/edgar/data/{row["cik"]}/')
               for i in r["src"]):
            return None
        numbers = [r.get(x["key"]) for x in columns]
        if not all(finite(v) and v >= 0 for v in numbers) or abs(sum(numbers) * 1e6 / total - 1) > .01:
            return None
        data.append(numbers)
    signals = []
    for column, before, after in zip(columns, *data):
        first, last = (ratio(v, sum(t)) for v, t in zip([before, after], data))
        if first is None or last is None or last - first < 20 or last < 30 or after <= before:
            continue
        signals.append(dict(name=column["name"], start=first, end=last, before=before * 1e6, after=after * 1e6,
                            oldUrl=refs[year["src"][0]-1]["url"], url=refs[now["src"][0]-1]["url"]))
    return max(signals, key=lambda r: r["end"] - r["start"], default=None)


DRIVERS = {x["cik"]: x for x in json.loads((BASE / "config/revenue_drivers.json").read_text(encoding="utf-8"))}


SHARES = {x["cik"]: x for x in json.loads((BASE / "config/share_changes.json").read_text(encoding="utf-8"))}


def share_changes(row, today):
    """Exact shares outstanding at two balance dates are not weighted averages."""
    item = SHARES.get(row["cik"])
    if (not item or row.get("scopeConflict") or not recent(item.get("filed"), today, 150)
            or item["acc"] != row.get("acc") or item["end"] != row.get("end")
            or not ACCN.fullmatch(item["acc"]) or not ACCN.fullmatch(item["prevAcc"])
            or item["acc"] == item["prevAcc"] or not 75 <= delta(item["end"], item["prevEnd"]) <= 105
            or not item["prevEnd"] <= item["prevFiled"] < item["filed"] or item["filed"] < item["end"]
            or not research_equity.valid(item["start"], item["endShares"], item["moves"])):
        return {}
    start, end = item["start"], item["endShares"]
    moves = [dict(label=research_equity.LABELS[k], shares=v, pct=ratio(v, start))
             for k, v in item["moves"].items()]
    return dict(start=start, end=end, pct=change(end, start), net=end - start,
                moves=sorted(moves, key=lambda v: -abs(v["shares"])), prevEnd=item["prevEnd"],
                acc=item["acc"], prevAcc=item["prevAcc"], filed=item["filed"])


def revenue_drivers(row, today):
    """Keep drivers separate from the signal. Absent product rows do not imply weak demand."""
    item = DRIVERS.get(row["cik"])
    if (not item or row.get("scopeConflict") or not recent(item.get("filed"), today, 150)
            or any(item[k] != row.get(k) for k in ("acc", "end", "tag")) or item["filed"] < item["end"]
            or not research_drivers.valid(item["lines"], row["sales"], row["base"])):
        return {}
    axis = {**research_drivers.AXES, "IREN:CloudAndMining": "AI 클라우드와 채굴"}.get(item["axis"])
    if not axis:
        return {}
    sales, base = row["sales"], row["base"]
    lines = [dict(name=name, now=a, prior=b, weight=ratio(a, sales), before=ratio(b, base),
                  points=ratio(a - b, base), growth=change(a, b)) for name, a, b in item["lines"]]
    lines.sort(key=lambda x: x["now"], reverse=True)
    driver = max(lines, key=lambda x: x["now"] - x["prior"])
    increase = driver["now"] - driver["prior"]
    out = dict(axis=axis, filed=item["filed"], lines=lines)
    if any(x["name"] == research_drivers.UNALLOCATED for x in lines):
        out["residual"] = True
    if increase > 0:
        out.update(leading=driver["name"], lift=driver["points"], flat=change(sales - increase, base))
    return out


def product_change(row, detail, drivers):
    """Archived product shifts are a secondary lead, never a pure operating signal."""
    if (detail.get("industry") in ("금융·부동산", "업종 미확인", None)
            or row.get("base", 0) < 10_000_000 or row.get("scopeConflict")):
        return
    candidates = [x for x in drivers["lines"] if x["name"] != research_drivers.UNALLOCATED
                  and x["now"] >= 10_000_000 and x["now"] > x["prior"]
                  and x["weight"] >= 30 and x["weight"] - x["before"] >= 20 - 1e-9]
    if candidates:
        x = max(candidates, key=lambda v: v["weight"] - v["before"])
        return dict(name=x["name"], before=x["prior"], after=x["now"], start=x["before"],
                    end=x["weight"], archived=True, filed=drivers["filed"])


def reference(statements, row, today):
    if not statements or not recent(statements.get("fetched"), today, 150):
        return {}
    c = statements.get("companies", {}).get(row["t"]) or {}
    return c if c.get("cik") == row["cik"] and c.get("currency") == "USD" else {}


def build(data, detail, row, extra, company, statements, today, quote):
    """Attach evidence, segregating dated references from current-accession facts."""
    out = governance(data, row, detail["management"], extra, today)
    evidence = operating_evidence(row, company, today)
    if evidence:
        out["evidence"] = evidence
    annual = extra.get("annual") or company.get("annual") or []
    years = annuals(annual, today)
    if years:
        out["years"] = years
        out["yearsSource"] = "annual" if extra.get("annual") else "watch"
    records = operating(company, row, today)
    if records:
        out["snapshot"] = statements["fetched"]
        out["retained"] = bool(statements.get("stale") or company.get("stale") or statements["fetched"] != str(today))
        out.update(records)
        notes = [x for x in company.get("scopeNotes", []) if x["end"] == row["end"] and x["kind"] == "quarterly"]
        if notes:
            out["reconciliation"] = notes[0]
        if company.get("splits") is None:
            for r in out["trend"]:
                r.pop("dilution", None)
                r.pop("perShare", None)
            for k in ("dilution", "perShare", "shares_dilutedGrowth"):
                out["current"].pop(k, None)
    elif extra.get("quarterly"):
        history = operating({"quarterly": extra["quarterly"]}, row, today)
        if history:
            out.update(history)
            out["checked"] = extra["checked"]
    if not records and (saved := archived(row, today)):
        if years:
            saved.pop("years", None)
            saved.pop("yearsSource", None)
        # Rechecked quarterly statements take priority. The excerpt may be
        # broader, but it must never overwrite directly checked values.
        current = {**saved.get("current", {}), **{k: v for k, v in out.get("current", {}).items() if finite(v)}}
        trend = {k: out[k] for k in ("trend", "known", "streak") if k in out}
        if len(saved.get("trend", [])) >= len(trend.get("trend", [])):
            trend = {}
        out.update(saved, current=current, **trend)
    if not records and extra.get("ttm", {}).get("end") == row["end"]:
        out.update(ttm=extra["ttm"].copy(), ttmChecked=extra["checked"])
    if extra.get("balance"):
        out["balance"] = extra["balance"]
    if years and "snapshot" not in out and out.get("yearsSource") == "watch":
        out.update(snapshot=statements["fetched"], retained=True)
    if out.get("current"):
        quote = reference_quote(row, quote, today)
        if quote.get("reference"):
            out["quote"] = quote
        ttm = out.get("ttm", {})
        cap = quote.get("market_cap")
        if positive(cap) and ttm and quote.get("asof", "") >= row["end"]:
            ttm.update(ps=ratio(cap, ttm.get("revenue"), 1), cashYield=ratio(ttm.get("fcf"), cap),
                       ownerYield=ratio(ttm.get("afterSbc"), cap), pe=ratio(cap, ttm.get("net_income"), 1))
        net_cash = out["current"].get("net_cash")
        if evidence.get("bridge"):
            assets = evidence["bridge"]
            net_cash = assets["cash"] - assets["debtExLease"] - assets["financeLease"]
        if finite(net_cash) and positive(cap) and positive(ttm.get("ps")):
            out["evSales"] = ratio(cap - net_cash, ttm.get("revenue"), 1)
        if quote.get("asof") and positive(ttm.get("ps")):
            ttm["asof"] = quote["asof"]
            margins = margin_sensitivity(out.get("years", []), ttm, cap, row["end"])
            if margins:
                out["margins"] = margins
    thesis = (data.get("stocks", {}).get(row["t"]) or {}).get("thesis") or {}
    if shares := share_changes(row, today):
        out["shares"] = shares
    if drivers := revenue_drivers(row, today):
        out["drivers"] = drivers
    if company and (change_mix := mix(row, thesis, today)):
        out["mix"] = change_mix
        detail["signal"] = "mix"
    elif drivers and (change_mix := product_change(row, detail, drivers)):
        out["mix"] = change_mix
        detail.setdefault("signal", "mix")
    if detail.get("signal"):
        # The growth lane's hard filters are unchanged. Reference facts explain
        # a potential failure but cannot create a new verified observation.
        ref = out.get("current", {})
        cumulative = out.get("ytd") or {}
        supplementary = dict(ref, cash=cumulative.get("ocf", ref.get("ocf")),
                             fcf=cumulative.get("fcf", ref.get("fcf")),
                             sbcPct=cumulative.get("sbcPct", ref.get("sbcPct")))
        facts = {**supplementary, **detail["financial"]}
        if not finite(facts.get("cash")) and finite(facts.get("ocf")):
            facts["cash"] = facts["ocf"]
        observation = dict(row)
        history = out.get("trend") or []
        if (not finite(row.get("prior")) and len(history) >= 2 and history[-1]["end"] == row["end"]
                and 79 <= delta(row["end"], history[-2]["end"]) <= 101 and finite(history[-2].get("yoy"))):
            out["referencePrior"] = observation["prior"] = history[-2]["yoy"]
        out.update(trigger=emerging.LABELS[detail["signal"]], checks=emerging.strength(observation, facts))
    return out


OPERATIONS = json.loads((BASE / "config/operating_evidence.json").read_text(encoding="utf-8"))


def operating_evidence(row, company, today):
    """A dated management claim remains a claim until the corresponding period is observed."""
    entry = OPERATIONS.get(str(row["cik"]))
    if (not entry or not recent(entry["date"], today, 550) or row["end"] < entry["end"]
            or not entry["url"].startswith(f'https://www.sec.gov/Archives/edgar/data/{row["cik"]}/')):
        return {}
    if row["end"] == entry["end"] and row["sales"] != entry["sales"]:
        return {}
    if entry.get("kind") == "statement":
        # The note is an analyst's interpretation tied to this filing. Never
        # turn it into company guidance or roll it over to a new statement.
        if any(entry[k] != row.get(k) for k in ("end", "sales", "base", "op", "old", "acc")):
            return {}
        drivers = revenue_drivers(row, today)
        if (drivers.get("filed") != entry["date"] or not ACCN.fullmatch(entry["acc"])
                or not entry["url"].endswith(f'/{entry["acc"].replace("-", "")}/{entry["acc"]}-index.html')):
            return {}
        return dict(entry, previous=False)
    previous = row["end"] > entry["end"]
    out = dict(entry, previous=previous)
    goal = entry["goal"]
    due = goal.get("extended", goal.get("due", goal.get("end")))
    out["state"] = "결과 미확인" if due < str(today) else "결과 대기"
    if previous:
        out.pop("bridge", None)
    if goal["type"] not in ("quarterRevenue", "annualRevenue"):
        return out
    series = "annual" if goal["type"] == "annualRevenue" else "quarterly"
    actual = [f for f in company.get(series, []) if abs(delta(f["end"], goal["end"])) <= 7
              and f["end"] > entry["end"] and f["end"] <= str(today) and finite(f.get("revenue"))
              and ((350 <= delta(f["end"], f["start"]) <= 380) if series == "annual"
                   else (79 <= delta(f["end"], f["start"]) <= 101))]
    if len(actual) == 1:
        n = actual[0]["revenue"]
        out.update(result=n, resultEnd=actual[0]["end"],
                   state="범위 미달" if n < goal["low"] else "상단 초과" if n > goal["high"] else "범위 안")
    return out


def peers(row, group, rows):
    """Compare operations independently of the availability of market estimates."""
    if row.get("scopeConflict") or not positive(row["sales"]):
        return {}
    subset = [rows[t] for t in group["peers"] if t in rows and positive(rows[t]["sales"])
              and not rows[t].get("scopeConflict") and finite(rows[t].get("op"))
              and abs(delta(row["end"], rows[t]["end"])) <= 31]
    if len(subset) < 3:
        return {}
    margins = [x["op"] / x["sales"] * 100 for x in subset]
    growth = [x["growth"] for x in subset]
    result = dict(tickers=[x["t"] for x in subset], growing=sum(x > 0 for x in growth),
                  profitable=sum(x > 0 for x in margins), medianGrowth=round(median(growth), 2),
                  medianMargin=round(median(margins), 2))
    result["aboveGrowth"] = sum(x < row["growth"] for x in growth)
    if finite(row.get("op")):
        result["aboveMargin"] = sum(x < row["op"] / row["sales"] * 100 for x in margins)
    return result


ARCHIVE = {x["cik"]: x for x in json.loads((BASE / "config/industry_reference.json").read_text(encoding="utf-8"))}


def archived(row, today):
    """Validate the numeric excerpt a second time when reading a new universe."""
    x = ARCHIVE.get(row["cik"])
    if not x or row.get("scopeConflict") or not recent(x.get("filed"), today, 150):
        return {}
    if (any(x.get(k) != row.get(k) for k in ("cik", "end", "acc", "tag")) or x["end"] > x["filed"]
            or x["now"].get("revenue") != row["sales"] or x["old"].get("revenue") != row["base"]
            or x["now"].get("op_income") != row.get("op") or x["old"].get("op_income") != row.get("old")):
        return {}
    now, old, bal = x["now"], x["old"], x["bal"]
    c = {**now, **bal}
    c.update(liquidity=ratio(bal.get("current_assets"), bal.get("current_liabilities"), 1),
             cashCover=ratio(bal.get("cash"), bal.get("current_liabilities"), 1),
             liabilitiesPct=ratio(bal.get("total_liabilities"), bal.get("total_assets")),
             dilution=change(now.get("shares"), old.get("shares")),
             shares_dilutedGrowth=change(now.get("shares_diluted"), old.get("shares_diluted")))
    if positive(now.get("shares")) and positive(old.get("shares")):
        c["perShare"] = change(now["revenue"] / now["shares"], old["revenue"] / old["shares"])
    for k in ("inventory", "receivables"):
        if positive(old.get(k)) and finite(now.get(k, bal.get(k))) and x.get("priorBalAcc"):
            c[k + "Growth"] = change(bal.get(k), old[k])
            c["priorBalAcc"] = x["priorBalAcc"]
    if finite(now.get("gross_profit")) and finite(old.get("gross_profit")) and positive(now["revenue"]):
        c["grossChange"] = round(100 * (now["gross_profit"]/now["revenue"] - old["gross_profit"]/old["revenue"]), 2)
    for short, long in (("leaseDue", "leaseLong"), ("due", "long")):
        if all(finite(bal.get(k)) and bal[k] >= 0 for k in (short, long)):
            c["debt"] = bal[short] + bal[long]
            break
    meta = {k: x[k] for k in ("filed", "acc", "span")}
    ytd = x["ytd"].copy()
    ytd.update(fcf=flow(ytd), sbcPct=ratio(ytd.get("sbc"), ytd.get("revenue")))
    result = dict(current=c, archive=meta, ytd=ytd)
    if positive(ytd.get("net_income")):
        ytd["conversion"] = ratio(ytd.get("ocf"), ytd["net_income"])
    if x.get("years") and len(x["years"]) == 3 and all(
            y["end"] <= y["filed"] <= x["filed"] and y["end"] < x["end"] for y in x["years"]) and all(
            350 <= delta(b["end"], a["end"]) <= 380 for a, b in zip(x["years"], x["years"][1:])):
        result["years"] = [{**y, "fcf": flow(y), "afterSbc": flow(y) - y["sbc"]
                            if finite(flow(y)) and finite(y.get("sbc")) else None} for y in x["years"]]
        result["yearsSource"] = "archive"
    if x.get("trend"):
        result.update(archived_trend(x))
    if x.get("ttm"):
        ttm = x["ttm"].copy()
        ttm.update(fcf=flow(ttm), margin=ratio(ttm.get("op_income"), ttm.get("revenue")),
                   netMargin=ratio(ttm.get("net_income"), ttm.get("revenue")), acc=x["fy"])
        if finite(ttm["fcf"]) and finite(ttm.get("sbc")):
            ttm["afterSbc"] = ttm["fcf"] - ttm["sbc"]
        result["ttm"] = ttm
    return result


def archived_trend(x):
    rows = x["trend"]
    if (rows[-1]["acc"] != x["acc"] or rows[-1]["end"] != x["end"]
            or rows[-1]["revenue"] != x["now"]["revenue"]
            or any(not (r["end"] <= r["filed"] <= x["filed"]) for r in rows)
            or any(a["end"] >= b["end"] for a, b in zip(rows, rows[1:]))):
        return {}
    known, streak = 0, 0
    lines = []
    for i, q in enumerate(rows):
        prior = rows[i-1] if i else None
        if prior and not 79 <= delta(q["end"], prior["end"]) <= 101:
            streak, known = 0, 0
        yoy = change(q["revenue"], q["prior"])
        record = dict(end=q["end"], acc=q["acc"], filed=q["filed"], revenue=q["revenue"],
                      yoy=yoy, margin=ratio(q["op"], q["revenue"]))
        if positive(q.get("shares")) and positive(q.get("priorShares")):
            record["perShare"] = change(q["revenue"] / q["shares"], q["prior"] / q["priorShares"])
        if q.get("nineMonths"):
            record["nineMonths"] = q["nineMonths"]
        lines.append(record)
        known = known + 1 if finite(yoy) else 0
        streak = streak + 1 if finite(yoy) and yoy >= 10 else 0
    return dict(trend=lines, known=known, streak=streak)


CLOSES = {x["cik"]: x for x in json.loads((BASE / "config/industry_prices.json").read_text(encoding="utf-8"))}


def reference_quote(row, quote, today):
    """An extra dated market cap can only support the secondary, historical comparison."""
    x = CLOSES.get(row["cik"])
    if (not x or row.get("scopeConflict") or not recent(x.get("asof"), today)
            or x["t"] != row["t"] or x["acc"] != row["acc"] or not positive(x.get("market_cap"))
            or not positive(x.get("price")) or positive(quote.get("market_cap"))
            or (quote and (quote.get("asof") != x["asof"] or not positive(quote.get("price"))
                          or abs(quote["price"]-x["price"]) > .0051))):
        return quote
    return dict(quote, ticker=x["t"], cik=x["cik"], price=x["price"], market_cap=x["market_cap"], asof=x["asof"],
                reference=True, source=quote.get("source") or "보관 종가", capSource="대조한 보관 시가총액")


def trailing_from_facts(gaap, row, annual, quarters, today):
    """Rebuild a company-wide TTM when the previous 10-K and a new 10-Q are available.

    Use only the current report's two YTD columns and the preceding full year,
    never a stale precomputed ratio. A conflicted component is unknown.
    """
    if not annual or not quarters or row.get("scopeConflict") or row.get("cik") in CLOUD.values():
        # The cloud names need separate checks on the scope of revenue/equipment.
        return {}
    fy, q = annual[-1], quarters[-1]
    if (q["end"] != row["end"] or q.get("acc") != row["acc"] or q.get("revenue") != row["sales"]
            or q.get("op_income") != row.get("op") or fy["filed"] > q["filed"] or not recent(q["filed"], today, 150)
            or not 0 <= delta(fy["filed"], fy["end"]) <= 150 or not ACCN.fullmatch(fy["acc"])):
        return {}
    start = str(day(fy["end"]) + dt.timedelta(days=1))
    span = delta(row["end"], start)
    if min(abs(span-n) for n in (90, 181, 272)) > 12:
        return {}
    fields = dict(revenue=row["tag"], op_income="OperatingIncomeLoss", net_income="NetIncomeLoss",
                  ocf="NetCashProvidedByUsedInOperatingActivities",
                  capex="PaymentsToAcquirePropertyPlantAndEquipment", sbc="ShareBasedCompensation")
    values = {}
    for field, tag in fields.items():
        for x in gaap.get(tag, {}).get("units", {}).get("USD", []):
            if (x.get("accn") != q["acc"] or x.get("filed") != q["filed"] or x.get("form") not in ("10-Q", "10-Q/A")
                    or not finite(x.get("val"))):
                continue
            end = x.get("end")
            if (x.get("start") == start and end == q["end"] or
                    x.get("start") == fy["start"] and abs(delta(q["end"], end)-365) <= 10
                    and abs(delta(end, fy["start"])-span) <= 10):
                values.setdefault(end, {}).setdefault(field, set()).add(x["val"])
    if len(values) != 2 or q["end"] not in values:
        return {}
    prior_end = next(k for k in values if k != q["end"])
    amounts = {}
    for k in fields:
        pair = [values[end].get(k, set()) for end in (q["end"], prior_end)]
        if not finite(fy.get(k)) or any(len(s) != 1 for s in pair):
            continue
        now, old = [next(iter(s)) for s in pair]
        n = fy[k] + now - old
        if k in ("capex", "sbc", "revenue") and min(fy[k], now, old, n) < 0:
            continue
        amounts[k] = n
    if not positive(amounts.get("revenue")):
        return {}
    amounts.update(fcf=flow(amounts), margin=ratio(amounts.get("op_income"), amounts["revenue"]),
                   netMargin=ratio(amounts.get("net_income"), amounts["revenue"]), acc=fy["acc"],
                   periodStart=str(day(prior_end)+dt.timedelta(days=1)), end=q["end"])
    if finite(amounts.get("fcf")) and finite(amounts.get("sbc")):
        amounts["afterSbc"] = amounts["fcf"] - amounts["sbc"]
    return amounts
