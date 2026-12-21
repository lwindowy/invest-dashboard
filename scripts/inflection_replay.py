"""Re-run the pre-price operating screen on a frozen SEC FSDS archive.

Optional offline research tool, not part of the live collector. Install duckdb
and point --archive at data/ from the revision below. Only SEC factual data,
never code from the mirror, is read. Dates are filing or acceptance, whichever
came later. No observations from later filings enter an earlier screen.
"""
import argparse
import csv
import datetime as dt
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import emerging
import price_paths

MIRROR = "https://github.com/giladwasserman-cmyk/mf-sec-data"
REVISION = "b36a681b0ea2851a09b64238edcf519883045dce"
END = dt.date(2026, 9, 30)
START = dt.date(2014, 1, 1)
SALES = ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet")
SHARES = "WeightedAverageNumberOfSharesOutstandingBasic"
FLOWS = ("NetCashProvidedByUsedInOperatingActivities", "PaymentsToAcquirePropertyPlantAndEquipment",
         "ShareBasedCompensation")
FIELDS = [*SALES, "OperatingIncomeLoss", "NetIncomeLoss", "GrossProfit", "AssetsCurrent",
          "LiabilitiesCurrent", "Liabilities", "Assets", SHARES, *FLOWS]


CASH_SOURCE = "https://github.com/nolanCishim/sec-financial-statements/tree/e6bb54a4cc5847bbfaf89c2fee28ca777e332625/data"


def add_cash(compact, folder, output):
    """The longer archive was curated without cash flows.

    Attach separately tabulated facts for the same accession, issuer, report
    date, form and fiscal period. This archive does not expose dimensions.
    Discard every ambiguous figure, rather than picking one transaction.
    """
    import duckdb
    db = duckdb.connect(config={"threads": 3, "memory_limit": "2300MB"})
    db.execute("SET enable_progress_bar = false")
    db.execute("CREATE TABLE source AS SELECT * FROM read_parquet(?)", [str(compact)])
    tags = ",".join("'" + k + "'" for k in FLOWS)
    cols, updates = [], []
    for k in FLOWS:
        for span in (1, 2, 3, 4):
            for lag in (0, 1):
                name = f"v{FIELDS.index(k)}_{span}_{lag}"
                cols.append(f"max(v) FILTER (WHERE tag='{k}' AND qtrs={span} AND lag={lag}) AS {name}")
                updates.append(f"{name}=j.{name}")
    # Batches keep the optional rerun below a few GiB of RAM.
    for file in sorted(folder.glob("fundamentals_*.parquet")):
        sql = f"""
        WITH matched AS (
          SELECT s.adsh, p.tag, p.qtrs, p.value AS amount,
                 CASE WHEN s.ending=p.period_end THEN 0
                      WHEN abs(s.ending-p.period_end-365)<=10 THEN 1 END AS lag
          FROM read_parquet(?) p JOIN source s ON p.adsh=s.adsh AND try_cast(p.cik AS BIGINT)=s.cik
              AND p.form=s.form AND p.period=s.ending AND p.fp=s.fp
          WHERE p.uom='USD' AND p.tag IN ({tags}) AND isfinite(p.value)
              AND p.qtrs IN (1,2,3,4)
        ), unambiguous AS (
          SELECT adsh,tag,qtrs,lag, if(min(amount)=max(amount),max(amount),NULL) AS v
          FROM matched WHERE lag IS NOT NULL GROUP BY ALL
        )
        UPDATE source SET {','.join(updates)}
        FROM (SELECT adsh,{','.join(cols)} FROM unambiguous GROUP BY adsh) j
        WHERE j.adsh=source.adsh
        """
        db.execute(sql, [str(file)])
    count = db.execute("SELECT count(*) FROM source WHERE v11_1_0 IS NOT NULL").fetchall()[0][0]
    if not count:
        raise ValueError("No YTD cash flows matched")
    print(count, "quarterly cash flow reports", flush=True)
    db.sql("SELECT * FROM source ORDER BY submitted,adsh").write_parquet(str(output))
    db.close()


def extract(archive, path):
    """Reduce the public-domain numeric facts to one line per filing.

    SEC FSDS ddate and period are normalized to month-end. Window alignment
    below allows for different 52/53-week fiscal years. Keep all issuers, even
    those no longer trading. A conflicting value for a required key is unusable.
    """
    import duckdb
    connection = duckdb.connect(config={"threads": 4, "memory_limit": "2300MB"})
    connection.execute("SET enable_progress_bar = false")
    expressions = []
    for i, tag in enumerate(FIELDS):
        is_stock = tag in ("AssetsCurrent", "LiabilitiesCurrent", "Liabilities", "Assets")
        for duration in ((0,) if is_stock else (1, 2, 3, 4)):
            if duration > 1 and tag not in (*SALES, *FLOWS, "NetIncomeLoss", "OperatingIncomeLoss"):
                continue
            for y in ([0] if is_stock else [0, 1]):
                name = f"v{i}_{duration}_{y}"
                expressions.append(f"""max(v) FILTER
                    (WHERE tag='{tag}' AND qtrs='{duration}' AND lag={y}) AS {name}""")
    tags = ",".join("'" + t + "'" for t in FIELDS)
    sql = f"""
    WITH filings AS (
      SELECT adsh, try_cast(cik AS BIGINT) AS cik, sic, form, fp,
             try_strptime(period,'%Y%m%d')::DATE AS ending,
             greatest(strptime(filed,'%Y%m%d')::DATE, cast(accepted AS DATE)) AS submitted
      FROM read_csv(?, delim='\t', quote='', all_varchar=true)
      WHERE form IN ('10-Q','10-K') AND filed IS NOT NULL AND accepted IS NOT NULL
    ), raw AS (
      SELECT adsh, tag, qtrs, try_cast(value AS DOUBLE) AS v, try_strptime(ddate,'%Y%m%d')::DATE AS stamp
      FROM read_csv(?, delim='\t', quote='', all_varchar=true)
      WHERE tag IN ({tags}) AND starts_with(version,'us-gaap/') AND segments IS NULL AND coreg IS NULL
      AND uom=if(tag='{SHARES}','shares','USD')
    ), records AS (
      SELECT *, CASE WHEN stamp=ending THEN 0 WHEN abs(ending-stamp-365)<=10 THEN 1 END AS lag
      FROM filings JOIN raw USING (adsh) WHERE isfinite(v)
      AND cik>0 AND submitted-ending BETWEEN 0 AND 150
    ), unique_values AS (
      SELECT adsh, cik, sic, form, fp, ending, submitted, tag, qtrs, lag,
             if(min(v)=max(v),min(v),NULL) AS v
      FROM records WHERE lag IS NOT NULL GROUP BY ALL
    )
    SELECT adsh, cik, sic, form, fp, ending, submitted, {','.join(expressions)}
    FROM unique_values GROUP BY ALL
    """
    for y in range(2013, 2027):
        for q in range(1, 5):
            if y == 2026 and q == 4:
                break
            name = f"{y}q{q}.tsv.gz"
            inputs = [str(archive / table / name) for table in ("sub", "num")]
            cmd = "CREATE TABLE compact AS " if y == 2013 and q == 1 else "INSERT INTO compact "
            connection.execute(cmd + sql, inputs)
        print(f"Read through {y}", flush=True)
    connection.table("compact").write_parquet(str(path))
    connection.close()


def filings(path):
    import duckdb
    result = duckdb.connect().execute("SELECT * FROM read_parquet(?) ORDER BY submitted, adsh", [str(path)])
    names = [d[0] for d in result.description]
    for chunk in iter(lambda: result.fetchmany(2000), []):
        for record in chunk:
            raw = dict(zip(names, record))
            values = {}
            for k, v in raw.items():
                if v is not None and k.startswith("v"):
                    f, q, y = map(int, k[1:].split("_"))
                    values[FIELDS[f], q, y] = v
            yield dict(cik=raw["cik"], sic=raw["sic"], acc=raw["adsh"], form=raw["form"],
                       fp=raw["fp"], end=raw["ending"], filed=raw["submitted"], v=values)


def ratio(a, b, scale=100):
    return round(a / b * scale, 3) if a is not None and b is not None and b > 0 else None


def pick_filing(history, row, lag, form):
    matches = [x for x in history if x["filed"] <= row["filed"] and x["form"] == form
               and abs((row["end"] - x["end"]).days - lag) <= 11]
    return matches[0] if len(matches) == 1 else None


def delta(a, b):
    if a is not None and b is not None and b > 0:
        return round((a / b - 1) * 100, 2)


def observations(source):
    """Single forward pass. Only 10-Q is a decision date. Derive prior Q4 only for context."""
    prev, known = defaultdict(list), set()
    last = None
    for f in source:
        if last and f["filed"] < last:
            raise ValueError("filings must be in acceptance order")
        last = f["filed"]
        key = f["cik"], f["end"], f["form"]
        if key in known or f["filed"] > END:
            continue
        known.add(key)
        company = prev[f["cik"]]
        company[:] = [x for x in company if (f["end"] - x["end"]).days <= 475]
        company.append(f)
        sic = str(f["sic"] or "")
        if (f["form"] != "10-Q" or f["fp"] not in ("Q1", "Q2", "Q3") or not sic.isdigit()
                or not 0 < int(sic) < 9000 or 6000 <= int(sic) < 6800):
            continue
        v = f["v"]
        op, old = (v.get(("OperatingIncomeLoss", 1, y)) for y in (0, 1))
        pairs = {k: (v[k,1,0], v[k,1,1]) for k in SALES if (k,1,0) in v and (k,1,1) in v}
        # A legacy tag is useful for older issuers. Never resolve contradictory totals by performance.
        if None in (op, old) or len(set(pairs.values())) != 1:
            continue
        tag = next(iter(pairs))
        sales, base = pairs[tag]
        if sales < 0 or base <= 0:
            continue
        prior = None
        before = pick_filing(company, f, 91, "10-K" if f["fp"] == "Q1" else "10-Q")
        prior_acc = []
        if before:
            if f["fp"] != "Q1":
                prior = delta(*(before["v"].get((tag, 1, y)) for y in (0, 1)))
            else:
                q3 = pick_filing(company, f, 182, "10-Q")
                if q3 and q3["fp"] == "Q3":
                    try:
                        a, b = (before["v"][tag, 4, y] - q3["v"][tag, 3, y] for y in (0, 1))
                    except KeyError:
                        pass
                    else:
                        if a >= 0 and b > 0:
                            prior = delta(a, b)
                            prior_acc.append(q3["acc"])
            if prior is not None:
                prior_acc.append(before["acc"])
        q = int(f["fp"][-1])
        fy = pick_filing(company, f, 91 * q, "10-K")

        def trailing(field):
            try:
                if fy:
                    return fy["v"][field,4,0] + v[field,q,0] - v[field,q,1]
            except KeyError:
                return None

        shares, previous = (v.get((SHARES, 1, y)) for y in (0, 1))
        row = {k: f[k] for k in ("cik", "end", "acc", "filed", "sic")}
        row.update(tag=tag, sales=sales, base=base, growth=delta(sales, base), op=op, old=old, prior=prior,
                   priorAcc=prior_acc, margin=ratio(op, sales), oldMargin=ratio(old, base),
                   gross=ratio(v.get(("GrossProfit", 1, 0)), sales), shares=shares, previousShares=previous, dilution=delta(shares, previous),
                   liquidity=ratio(v.get(("AssetsCurrent", 0, 0)), v.get(("LiabilitiesCurrent", 0, 0)), 1),
                   liabilities=ratio(v.get(("Liabilities", 0, 0)), v.get(("Assets", 0, 0))),
                   ttmRevenue=trailing(tag), ttmNet=trailing("NetIncomeLoss"), annualAcc=fy and fy["acc"])
        row["signal"] = emerging.signal(row)
        ytd = v.get((tag, q, 0))
        ocf, capex, sbc = (v.get((t, q, 0)) for t in FLOWS)
        per_share = delta(sales / shares, base / previous) if (shares or 0) > 0 and (previous or 0) > 0 else None
        cash = dict(liquidity=row["liquidity"], dilution=row["dilution"], liabilitiesPct=row["liabilities"],
                    perShare=per_share, cash=ocf, sbcPct=ratio(sbc, ytd),
                    fcf=ocf-capex if ocf is not None and capex is not None and capex >= 0 else None)
        checks = emerging.strength(row, cash)
        trailing_cash, trailing_ppe, trailing_sbc = (trailing(t) for t in FLOWS)
        fcf = None
        if trailing_cash is not None and trailing_ppe is not None and trailing_ppe >= 0:
            fcf = trailing_cash - trailing_ppe
        row.update(clear=len(checks["clear"]), missing=len(checks["missing"]),
                   misses=checks["fail"], unknown=checks["missing"], perShare=per_share,
                   ytdCash=ocf, ttmCash=trailing_cash, ttmCapex=trailing_ppe, ttmSbc=trailing_sbc, ttmFCF=fcf,
                   ttmOp=trailing("OperatingIncomeLoss"))
        yield row


def followup(row, history, years):
    matches = [x for x in history[row["cik"]] if x["tag"] == row["tag"]
               and abs((x["end"] - row["end"]).days - 365 * years) <= 11 and row["filed"] < x["filed"]]
    return matches[0] if len(matches) == 1 else None


def outcome(row, history, years):
    after = followup(row, history, years)
    if not after:
        return None
    rate = ((after["sales"] / row["sales"]) ** (1 / years) - 1) * 100
    return dict(rate=round(rate, 2), success=rate >= 20 - 1e-8 and after["op"] > 0,
                decline=after["sales"] < row["sales"], acc=after["acc"], filed=after["filed"])


def coverage(rows, output=None):
    """One opportunity per issuer, *before* requiring either signal or a known outcome.

    A separate recall test, not an investable portfolio. Fix the cohort and both
    screen labels up front. Keep the very first quarter even if a later one
    would have supplied a missing outcome or a more impressive growth rate.
    """
    cutoff = END - dt.timedelta(days=3 * 365 + 150 + 11)
    history, first = defaultdict(list), {}
    for row in rows:
        cik = row["cik"]
        history[cik].append(row)
        if row["filed"] < START or row["end"] > cutoff or not emerging.capture_eligible(row):
            continue
        if cik not in first:
            first[cik] = row, emerging.growth_rule(row), bool(row["signal"])

    def empty():
        return dict(n=0, known=0, doubled=0, declines=0)

    groups = {k: empty() for k in ("both", "growth", "early", "neither")}
    periods = {k: {g: empty() for g in groups} for k in ("before2020", "from2020")}
    seen_again, later_signal = empty(), empty()
    log = []
    for cik, (r, old, early) in first.items():
        group = ("both" if early else "growth") if old else ("early" if early else "neither")
        period = "before2020" if r["filed"].year < 2020 else "from2020"
        after = followup(r, history, 3)
        hit = after is not None and after["sales"] >= 2 * r["sales"] and after["op"] > 0
        # The next-year observation is an audit of subsequent recognition only.
        # It never changes the starting classification or the outcome denominator.
        review = [x for x in history[cik] if not (early or old) and x["tag"] == r["tag"]
                  and 0 < (x["filed"] - r["filed"]).days <= 365 and r["end"] < x["end"]]
        later = next((x for x in review if x["signal"] or emerging.growth_rule(x)), None)
        cells = [groups[group], periods[period][group]]
        if review:
            cells.append(seen_again)
        if later:
            cells.append(later_signal)
        for cell in cells:
            cell["n"] += 1
            if after is not None:
                cell["known"] += 1
                cell["doubled"] += int(hit)
                cell["declines"] += int(after["sales"] < r["sales"])
        if output:
            def source(item):
                if not item:
                    return ""
                acc = item["acc"].replace("-", "")
                return f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{item['acc']}-index.html"
            log.append([cik, r["sic"], r["filed"], r["end"], r["tag"], r["sales"], r["growth"],
                        r["prior"], r["op"], r["margin"], r["oldMargin"], int(old),
                        emerging.LABELS.get(r["signal"], ""), source(r), len(review) if group == "neither" else None,
                        later and later["filed"],
                        source(later), after and after["filed"], after and after["end"],
                        after and after["sales"], after and after["op"], source(after),
                        "미확인" if not after else "충족" if hit else "미달"])
    if output:
        with output.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["CIK", "업종 코드", "첫 공시일", "첫 결산일", "매출 항목", "매출(달러)",
                             "매출 증감(%)", "직전 성장(%)", "영업손익(달러)", "영업이익률(%)",
                             "전년 동기 영업이익률(%)", "기존 성장 충족(1)", "초기 변화", "첫 공시",
                             "양쪽 미포착 후 365일 내 공시 수", "365일 내 첫 신호일", "후속 신호 공시", "3년 뒤 공시일",
                             "3년 뒤 결산일", "3년 뒤 매출(달러)", "3년 뒤 영업손익(달러)", "3년 뒤 공시",
                             "매출 2배와 영업흑자"])
            writer.writerows(log)
    return dict(through=str(cutoff), groups=groups, rechecked=seen_again, later=later_signal, **periods)


def compare(rows, years, split=None, *, quality=False, similar=False):
    """First eligible signal per CIK. Match a non-signal in the information set, before seeing outcomes."""
    history = defaultdict(list)
    groups = defaultdict(list)
    for r in rows:
        history[r["cik"]].append(r)
        if r["base"] >= 10_000_000 and r["sales"] > 0 and not r["signal"]:
            groups[r["sic"], r["tag"], r["end"].year].append(r)
    # Allow 150 days after the final comparable period for the report to arrive.
    cutoff = END - dt.timedelta(days=365 * years + 150 + 11)
    seen, used = set(), set()
    candidates, matches, dates = [], [], []
    for r in rows:
        if (not r["signal"] or r["filed"] < START or r["end"] > cutoff or r["cik"] in seen
                or (split and r["signal"] != split) or (quality and r.get("clear") != 8)):
            continue
        seen.add(r["cik"])
        candidates.append(outcome(r, history, years))
        def controls():
            for y in range(r["end"].year - 1, r["end"].year + 2):
                for p in groups[r["sic"], r["tag"], y]:
                    # A harder control holds near-term growth and current
                    # profitability approximately constant.
                    if similar and (abs(p["growth"] - r["growth"]) > 10 or (p["op"] > 0) != (r["op"] > 0)
                                    or abs(p["margin"] - r["margin"]) > 15):
                        continue
                    if (p["filed"] <= r["filed"] and p["cik"] != r["cik"] and p["acc"] not in used
                            and abs((p["end"] - r["end"]).days) <= 31
                            and .5 <= p["sales"] / r["sales"] <= 2):
                        yield p
        peer = min(controls(), key=lambda p: (abs(math.log(p["sales"]/r["sales"])), p["acc"]), default=None)
        if peer:
            used.add(peer["acc"])
            matches.append((candidates[-1], outcome(peer, history, years)))
            dates.append(r["filed"])

    def stats(items):
        good = [a for a in items if a is not None]
        return dict(covered=len(good), wins=sum(x["success"] for x in good),
                    declines=sum(x["decline"] for x in good),
                    median=round(median(x["rate"] for x in good), 2) if good else None)
    pairs = [(a, b) for a, b in matches if a and b]
    def period(after):
        covered = [(a, b) for (a, b), d in zip(matches, dates) if a and b and (d.year >= 2020) == after]
        return dict(signal=stats([a for a, _ in covered]), control=stats([b for _, b in covered]))

    # Counts and worst/best case bounds on the percentage point difference
    # with ALL matched issuers, preserving any known outcome in a partial pair.
    one = stats([a for a, _ in matches])
    two = stats([b for _, b in matches])
    bounds = {}
    if matches:
        size = len(matches)
        diff = one["wins"] - two["wins"]
        bounds = dict(low=round(100 * (diff - (size - two["covered"])) / size, 2),
                      high=round(100 * (diff + size - one["covered"]) / size, 2))
    return dict(years=years, through=str(cutoff), signals=len(candidates), all=stats(candidates),
                before2020=period(False), from2020=period(True), bounds=bounds,
                onlySignal=sum(a["success"] and not b["success"] for a, b in pairs),
                onlyControl=sum(b["success"] and not a["success"] for a, b in pairs),
                matched=len(matches), signalOutcomes=sum(bool(a) for a, _ in matches),
                peerOutcomes=sum(bool(b) for _, b in matches),
                signal=stats([a for a, _ in pairs]), control=stats([b for _, b in pairs]))


def example(ex, history):
    """Price at the end of the next trading week, using only reports already filed at the event."""
    target, event = ex["ticker"], dt.date.fromisoformat(ex["filed"])
    asof = dt.date.fromisoformat(ex["asof"])
    if (asof - event).days != 11 - event.weekday():
        raise ValueError("case price must be from Friday of the next week")
    group, target_row = [], None
    for t, source in ex["closes"].items():
        eligible = [r for r in history[source["cik"]] if 0 <= (event - r["filed"]).days <= 150
                    and (event - r["end"]).days <= 180]
        if not eligible:
            continue
        r = max(eligible, key=lambda x: x["end"])
        if not all(emerging.finite(source[k]) and source[k] > 0 for k in ("raw", "basis")):
            raise ValueError("invalid case price")
        price = source["raw"] * source["basis"]
        if t == target:
            if r["filed"] != event:
                raise ValueError("case filing is missing")
            target_row = r
        cap = (price * r["shares"]) if price > 0 and (r["shares"] or 0) > 0 else None
        group.append(dict(t=t, cik=r["cik"], end=r["end"], acc=r["acc"], filed=r["filed"],
                          annualAcc=r["annualAcc"], price=round(price, 4), shares=r["shares"],
                          sales=r["ttmRevenue"], profit=r["ttmNet"],
                          ps=ratio(cap, r["ttmRevenue"], 1), pe=ratio(cap, r["ttmNet"], 1)))
    if not target_row:
        raise ValueError("no contemporaneous target")
    if len(group) != len({p["cik"] for p in group}):
        raise ValueError("duplicate peer in price example")
    peers = [p for p in group if p["t"] != target and
             abs((p["end"] - target_row["end"]).days) <= 100]
    company = next(p for p in group if p["t"] == target)
    result = dict(target_row, quoteDate=asof, pricing=company, peers=peers,
                  after=outcome(target_row, history, 1), third=outcome(target_row, history, 3))
    for key in ("ps", "pe"):
        sample = [p[key] for p in peers if p[key] is not None and p[key] > 0]
        if len(sample) >= 3 and company[key] is not None:
            result[key + "Median"] = round(median(sample), 3)
    return result


def report(rows, audit=None):
    data = Path(__file__).resolve().parents[1] / "config" / "inflection_prices.json"
    prices = json.loads(data.read_text(encoding="utf-8"))
    history = defaultdict(list)
    for r in rows:
        history[r["cik"]].append(r)
    examples = [example(ex, history) for ex in prices.pop("examples")]
    # Preselected cases only, after every input and comparison firm is frozen.
    observed_paths = json.loads(data.with_name("price_paths.json").read_text(encoding="utf-8"))
    paths = {(x["t"], x["asof"]): x["path"] for x in observed_paths}
    if len(observed_paths) != len(paths) or len(paths) != len(examples):
        raise ValueError("price paths do not match examples")
    for r in examples:
        path = paths.pop((r["pricing"]["t"], str(r["quoteDate"])))
        r["returns"] = price_paths.describe(path, r["quoteDate"], END)
    considered = [r for r in rows if r["filed"] >= START]
    observed = [r for r in considered if r.get("ytdCash") is not None]
    return dict(source=MIRROR + "/tree/" + REVISION, start=START, end=END, filings=len(considered),
                issuers=len(set(r["cik"] for r in considered)),
                byType=dict(Counter(x["signal"] for x in considered if x["signal"])),
                comparisons=[compare(rows, y) for y in (1, 3)], coverage=coverage(rows, audit),
                cashSource=CASH_SOURCE, cashStart=min((r["filed"] for r in observed), default=None),
                cashEnd=max((r["filed"] for r in observed), default=None),
                quality=[compare(rows, y, quality=True) for y in (1, 3)]
                if any(r["clear"] == 8 for r in rows) else [],
                similar=[compare(rows, y, similar=True) for y in (1, 3)],
                byRule={k: compare(rows, 1, k) for k in emerging.LABELS if k != "mix"},
                prices=prices, examples=examples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="optional input to rebuild --compact")
    parser.add_argument("--compact", type=Path, required=True)
    parser.add_argument("--cash", type=Path, help="directory of the supplementary SEC data sets")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--audit", type=Path, help="optional company-by-company three-year recall CSV")
    parser.add_argument("--directory", type=Path, help="archived 2024 SEC ticker directory")
    parser.add_argument("--prices", type=Path, help="archived 2024 market data file")
    parser.add_argument("--original", type=Path, help="March 2023 SEC identifier list for the multi-period check")
    parser.add_argument("--daily", type=Path, help="directory of thecaliskan-YYYY-MM-DD.json closes")
    parser.add_argument("--sub", type=Path, help="SEC sub/ with original instance names, defaults to archive/sub")
    args = parser.parse_args()
    if args.archive:
        extract(args.archive, args.compact)
    inputs = args.compact
    if args.cash:
        inputs = args.compact.with_suffix(".cash.parquet")
        add_cash(args.compact, args.cash, inputs)
    windows = list(observations(filings(inputs)))
    report_data = report(windows, args.audit)
    if args.directory or args.prices:
        if not (args.directory and args.prices and report_data["quality"]):
            parser.error("the panel needs prices, a directory and the supplementary cash flow data")
        from inflection_panel import experiment
        report_data["panel"] = experiment(windows, args.directory, args.prices, outcome)
    if args.daily or args.original or args.sub:
        folder = args.sub or (args.archive and args.archive / "sub")
        if not (args.daily and args.original and folder and "panel" in report_data):
            parser.error("rolling checks need the historical panel, SEC sub/, --daily and --original")
        from inflection_panel import rolling
        report_data["rolling"] = rolling(windows, args.directory, args.original, folder, args.daily, outcome)
    print(report_data["comparisons"])
    args.out.write_text(json.dumps(report_data, ensure_ascii=False, separators=(",", ":"), default=str,
                                   allow_nan=False) + "\n", encoding="utf-8")
