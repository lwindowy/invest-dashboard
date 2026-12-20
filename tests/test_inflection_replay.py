"""Ensure a signal sees only information at filing time. No DuckDB dependency in CI."""
from collections import defaultdict
import csv
import datetime as dt
import tempfile
import json
from pathlib import Path
import unittest

import emerging
import inflection_panel as panel
import inflection_replay as replay

DATE = dt.date.fromisoformat
UNIT = 1_000_000
BASE = Path(__file__).resolve().parents[1]


def filing(issuer, stamp, filed, fp, sales, base, op, old, **kw):
    span = 4 if fp == "FY" else 1
    v = {("Revenues", span, 0): sales*UNIT, ("Revenues", span, 1): base*UNIT,
         ("OperatingIncomeLoss", span, 0): op*UNIT, ("OperatingIncomeLoss", span, 1): old*UNIT}
    return dict(dict(cik=issuer, acc=f"{issuer}-{filed}", end=DATE(stamp), filed=DATE(filed),
                     fp=fp, form="10-K" if fp == "FY" else "10-Q", sic=3674, v=v), **kw)


def q2(issuer, sales=120, old=5, **kw):
    return dict(filing(issuer, "2021-06-30", "2021-08-03", "Q2", sales, 100, 15, old), **kw)


def after(issuer, sales, op=10, **kw):
    return filing(issuer, "2022-06-30", "2022-08-01", "Q2", sales, 120, op, 15, **kw)


class AsFiled(unittest.TestCase):
    def test_lookahead_and_contradictory_totals(self):
        now, later = q2(1), after(1, 160)
        rows = list(replay.observations([now, dict(now, acc="late"), later]))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], next(replay.observations([now])))
        self.assertEqual(rows[0]["signal"], emerging.signal(rows[0]))
        self.assertIsNone(rows[0]["prior"])
        with self.assertRaises(ValueError):
            list(replay.observations([later, now]))
        now["v"].update({("SalesRevenueNet", 1, 0): 100 * UNIT, ("SalesRevenueNet", 1, 1): 90 * UNIT})
        self.assertFalse(list(replay.observations([now])))
        self.assertFalse(list(replay.observations([q2(2, sic=6199)])))
        self.assertFalse(list(replay.observations([q2(2, filed=DATE("2026-10-01"))])))

    def test_prior_fourth_quarter_uses_two_annual_comparatives_and_two_nine_month_ones(self):
        q3 = filing(1, "2020-09-30", "2020-11-02", "Q3", 105, 100, 9, 9)
        q3["v"].update({("Revenues", 3, 0): 300*UNIT, ("Revenues", 3, 1): 250*UNIT})
        annual = filing(1, "2020-12-31", "2021-02-19", "FY", 420, 350, 40, 35)
        first = filing(1, "2021-03-31", "2021-05-01", "Q1", 130, 100, 14, 12)
        before, current = list(replay.observations([q3, annual, first]))
        self.assertEqual(current["prior"], 20)
        self.assertEqual(current["signal"], "scale")
        self.assertEqual(current["ttmRevenue"], 450*UNIT)
        self.assertEqual(set(current["priorAcc"]), {q3["acc"], annual["acc"]})
        self.assertIsNone(before["ttmRevenue"])
        q3["v"].pop(("Revenues", 3, 1))
        self.assertIsNone(list(replay.observations([q3, annual, first]))[-1]["signal"])

    def test_same_information_matching_and_missing_outcomes(self):
        # The closest company was filed a day too late. No matching on outcome or backfill.
        signals = [q2(1), q2(2, sales=110, old=14), q2(3, sales=120, old=14, filed=DATE("2021-08-04"))]
        rows = list(replay.observations(signals+[after(1, 144), after(2, 100), after(3, 160)]))
        result = replay.compare(rows, 1)
        self.assertEqual((result["matched"], result["signal"]["wins"], result["control"]["wins"]), (1, 1, 0))
        self.assertEqual(result["control"]["declines"], 1)
        self.assertEqual(result["onlySignal"], 1)
        self.assertEqual(result["bounds"], dict(low=100, high=100))
        missing = replay.compare([x for x in rows if not (x["cik"] == 2 and x["end"].year == 2022)], 1)
        self.assertEqual(missing["signal"]["covered"], 0)
        self.assertEqual(missing["bounds"], dict(low=0, high=100))
        self.assertEqual(replay.compare(rows, 1, quality=True)["signals"], 0)
        self.assertEqual(replay.compare(rows, 1, similar=True)["matched"], 1)
        rows[1]["margin"] = -50
        self.assertEqual(replay.compare(rows, 1, similar=True)["matched"], 0)

    def test_first_hit_only_and_positive_operating_result_required(self):
        source = [q2(1), filing(1, "2021-09-30", "2021-11-02", "Q3", 160, 120, 30, 5), after(1, 168, op=0)]
        rows = list(replay.observations(source))
        self.assertEqual(replay.compare(rows, 1)["signals"], 1)
        history = defaultdict(list, {1: rows})
        result = replay.outcome(rows[0], history, 1)
        self.assertFalse(result["success"])
        self.assertEqual(result["rate"], 40)
        rows[-1]["tag"] = "Reclassified"
        self.assertIsNone(replay.outcome(rows[0], history, 1))
        rows[-1]["tag"] = rows[0]["tag"]
        rows.append(dict(rows[-1], acc="conflict"))
        self.assertIsNone(replay.outcome(rows[0], history, 1))

    def test_recall_can_count_unflagged_winners_and_preserve_unknowns(self):
        first = list(replay.observations([q2(i) for i in range(1, 7)]))
        for r in first:
            r["prior"] = 14
        first[1].update(op=7*UNIT, signal=None)  # growth only, margin increased by less than 2%p
        first[2].update(prior=5)                 # early only
        for r in first[3:]:
            r.update(op=-UNIT, old=UNIT, signal=None)
        for r in first:
            self.assertEqual(r["signal"], emerging.signal(r))
        later = [dict(first[0], cik=i, end=DATE("2021-09-30"), filed=DATE("2021-11-03"))
                 for i in (4, 5)]
        after = [dict(r, end=DATE("2024-06-30"), filed=DATE("2024-08-05"),
                      sales=(90 if r["cik"] == 5 else 240)*UNIT, op=0 if r["cik"] == 2 else 5*UNIT)
                 for r in first[:5]]
        rows = first + later + after
        result = replay.coverage(rows)
        groups = result["groups"]
        self.assertEqual([groups[k]["doubled"] for k in ("both", "growth", "early", "neither")], [1, 0, 1, 1])
        self.assertEqual(groups["neither"], dict(n=3, known=2, doubled=1, declines=1))
        self.assertEqual(result["later"], dict(n=2, known=2, doubled=1, declines=1))
        self.assertEqual(groups, result["from2020"])
        # A conflicting outcome or missing comparative revenue tag cannot shift the index date.
        self.assertEqual(replay.coverage(rows+[after[3]])["groups"]["neither"]["known"], 1)
        without_later = replay.coverage(first + after)
        self.assertEqual(without_later["groups"], groups)
        self.assertFalse(without_later["later"]["n"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"audit.csv"
            self.assertEqual(replay.coverage(rows, path), result)
            with path.open(encoding="utf-8-sig") as stream:
                exported = list(csv.reader(stream))
            self.assertTrue(all(len(line) == len(exported[0]) for line in exported))
            self.assertEqual(len(exported), 7)
            self.assertEqual(exported[4][15], "2021-11-03")
            self.assertEqual(exported[-1][-1], "미확인")

    def test_recall_excludes_unavailable_or_immature_entries(self):
        r = next(replay.observations([q2(1)]))
        late = dict(r, prior=20, filed=DATE("2024-08-05"), end=DATE("2024-06-30"))
        c = replay.coverage([r, dict(r, prior=1, tag="SalesRevenueNet"), late])
        self.assertEqual(sum(v["n"] for v in c["groups"].values()), 0)

    def test_frozen_capture_counts_are_exhaustive(self):
        result = json.loads((BASE/"scripts/inflection_study.json").read_text(encoding="utf-8"))["coverage"]
        for k, group in result["groups"].items():
            for key, v in group.items():
                self.assertEqual(v, result["before2020"][k][key] + result["from2020"][k][key])
            self.assertLessEqual(group["doubled"] + group["declines"], group["known"])
            self.assertLessEqual(group["known"], group["n"])
        for key in ("n", "known", "doubled", "declines"):
            self.assertLessEqual(result["later"][key], result["rechecked"][key])
            self.assertLessEqual(result["rechecked"][key], result["groups"]["neither"][key])
        self.assertEqual(sum(x["doubled"] for x in result["groups"].values()), 161)
        self.assertEqual(result["groups"]["neither"]["doubled"], 122)
        self.assertEqual(result["later"]["doubled"], 57)

    def test_historical_panel_filters_duplicate_listings_and_future_dates(self):
        rows = [[1, "A", "A", "Nasdaq"], [1, "A", "B", "NYSE"], [2, "C", "C", "NYSE"],
                [3, "D", "C", "CBOE"], [4, "E", "E", "NYSE"], [5, "F", "F", "OTC"]]
        self.assertEqual(panel.identifiers(rows), {4:"E"})
        tick = dict(T="E", c=11.4, t=dt.datetime(2024, 12, 6, 21, tzinfo=dt.timezone.utc).timestamp()*1000)
        self.assertEqual(panel.closes(dict(status="OK", resultsCount=1, results=[tick])), {"E":11.4})
        self.assertEqual(panel.closes(dict(status="OK", resultsCount=2, results=[tick, tick])), {})
        with self.assertRaises(ValueError):
            panel.closes(dict(status="OK", resultsCount=1, results=[dict(tick, t=0)]))
        excluded = dict(next(replay.observations([q2(4)])), end=DATE("2024-09-30"), filed=DATE("2024-12-04"))
        self.assertFalse(panel.screen([excluded], {4:"E"}, {"E":11.4}))

    def test_panel_cutoff_filing_identity_and_date_are_not_interchangeable(self):
        row = dict(next(replay.observations([q2(4)])), end=DATE("2024-09-30"), filed=DATE("2024-12-03"))
        key = (row["cik"], row["acc"], row["end"])
        ids = {4: "AAA"}
        records = panel.screen([row], ids, {"AAA": 100}, instances={key: "AAA"})
        self.assertEqual(len(records), 1)
        self.assertFalse(panel.screen([row], ids, {"AAA": 100}, instances={key: "BBB"}))
        self.assertFalse(panel.screen([dict(row, filed=DATE("2024-12-04"))], ids, {"AAA": 100}))
        self.assertFalse(panel.screen([row, row], ids, {"AAA": 100}))
        with self.assertRaises(ValueError):
            panel.screen([row], ids, {"AAA": 100}, price_date=DATE("2024-12-13"))

    def test_followup_quotes_require_matching_security_date_and_share_basis(self):
        first, last = DATE("2024-06-07"), DATE("2025-06-06")
        prices = {first: {"A": 10, "SPY": 100}, last: {"A": 8, "SPY": 120}}
        start = dict(cik=1, shares=500)
        follow = dict(cik=1, end=DATE("2025-03-31"), acc="next", filed=DATE("2025-05-01"), previousShares=500)
        row = dict(t="A", quote=first, after=follow)
        identity = {(1, "next", follow["end"]): "A"}

        def get(entry=row, report=follow, verified=identity):
            return panel.market_outcome(entry, start, {"next":report}, verified, prices)

        x = get()
        self.assertEqual((x["end"], x["gain"], x["spy"], x["excess"]), (last, -20, 20, -40))
        self.assertTrue(x["loss"])
        self.assertFalse(x["beats"])
        self.assertEqual(get(dict(row, after=None))["missing"], "filing")
        self.assertEqual(get(dict(row, after=dict(follow, filed=DATE("2025-06-07"))))["missing"], "filing")
        self.assertEqual(get(report=dict(follow, cik=2))["missing"], "identity")
        self.assertEqual(get(verified={})["missing"], "identity")
        self.assertEqual(get(report=dict(follow, previousShares=1000))["missing"], "basis")
        del prices[last]["A"]
        self.assertEqual(get()["missing"], "close")
        del prices[last]["SPY"]
        with self.assertRaises(ValueError):
            get()

    def test_price_comparisons_preserve_denominators_and_separate_first_observations(self):
        data = json.loads((BASE/"scripts/inflection_study.json").read_text(encoding="utf-8"))["rolling"]
        firsts = {}
        for x in data["rows"]:
            firsts.setdefault(x["cik"], x)
            m = x["market"]
            self.assertEqual(DATE(m["end"]) - DATE(x["quote"]), dt.timedelta(weeks=52))
            self.assertNotEqual("gain" in m, "missing" in m)
            if "gain" in m:
                self.assertLessEqual(x["after"]["filed"], m["end"])
                gain = 100*(m["endPrice"]/m["startPrice"]-1)
                spy = 100*(m["endSPY"]/m["startSPY"]-1)
                self.assertEqual((m["gain"], m["spy"], m["excess"]), tuple(round(n,2) for n in (gain,spy,gain-spy)))
        self.assertEqual(panel.markets(data["rows"], firsts.values()), data["markets"])
        for group in data["markets"].values():
            self.assertEqual(group["total"], group["known"] + sum(group["missing"].values()))
            self.assertLessEqual(group["beats"], group["known"])
        self.assertLess(data["markets"]["sameDate"]["total"], data["markets"]["other"]["total"])
        self.assertTrue(any(x["clue"] and x["after"]["success"] and x["market"]["loss"] for x in data["rows"]))

    def test_all_rolling_outcomes_and_missing_comparisons_are_accounted_for(self):
        data = json.loads((BASE/"scripts/inflection_study.json").read_text(encoding="utf-8"))["rolling"]
        self.assertEqual(len(data["periods"]), 9)
        self.assertEqual(len(data["rows"]), sum(d["priced"] for d in data["periods"]))
        passing = [x for x in data["rows"] if x["clue"]]
        self.assertEqual(data["all"]["passing"], panel.summary(passing))
        self.assertTrue(any(x["after"]["decline"] for x in passing if x["after"]))
        self.assertEqual(sum(d["passing"] for d in data["periods"]), len(passing))
        self.assertEqual(data["first"]["passing"]["total"]+data["first"]["other"]["total"],
                         len({x["cik"] for x in data["rows"]}))
        for x in data["rows"]:
            self.assertLessEqual(x["filed"], x["asof"])
            self.assertLess(x["asof"], x["quote"])
            self.assertNotIn(x["t"], x["peers"])
            self.assertTrue(set(x["profitable"]) <= set(x["peers"]))
            self.assertEqual(bool(x["strict"]), len(x["profitable"]) >= 3)
            if x["after"]:
                self.assertLess(x["quote"], x["after"]["filed"])

    def test_selected_examples_include_misses_and_unfavorable_prices(self):
        data = json.loads((BASE/"scripts/inflection_study.json").read_text(encoding="utf-8"))
        examples = {r["filed"]: r for r in data["examples"]}
        for f, r in examples.items():
            self.assertEqual(r["signal"], emerging.signal(r))
            self.assertEqual(len(r["misses"]) + r["missing"] + r["clear"], 8)
            self.assertTrue(all(x["filed"] <= f < r["quoteDate"] for x in r["peers"]))
            self.assertEqual((DATE(r["quoteDate"]) - DATE(f)).days, 11 - DATE(f).weekday())
        self.assertEqual(examples["2022-08-08"]["clear"], 7)
        self.assertIn("주식보상", examples["2022-08-08"]["misses"][0])
        self.assertEqual(examples["2023-05-09"]["signal"], "turn")
        nvda = examples["2016-08-23"]
        self.assertGreater(nvda["pricing"]["pe"], nvda["peMedian"])
        self.assertFalse(examples["2014-05-21"]["after"]["success"])
        self.assertIsNone(examples["2023-05-26"]["signal"])
        for group in ("comparisons", "quality", "similar"):
            for record in data[group]:
                self.assertEqual(record["signal"]["covered"], record["control"]["covered"])
                self.assertLessEqual(record["signal"]["covered"], record["matched"])
                self.assertEqual(record["onlySignal"]-record["onlyControl"],
                                 record["signal"]["wins"]-record["control"]["wins"])


class PricePaths(unittest.TestCase):
    def test_drawdown_is_measured_from_an_earlier_peak_and_incomplete_weeks_are_omitted(self):
        import price_paths
        d = DATE("2024-10-11")
        end = d + dt.timedelta(weeks=52)
        path = [100, 120, 60, 140] + [110]*49
        summary = price_paths.describe(path, d, end)
        self.assertEqual(summary["periods"], {"52": dict(gain=10, drawdown=-50, peak=1, trough=2, bottom=-40)})
        with self.assertRaises(ValueError):
            price_paths.describe(path[:-1], d, end)
        with self.assertRaises(ValueError):
            price_paths.describe(path[:-1] + [float("inf")], d, end)

    def test_last_trade_in_a_holiday_week_duplicate_or_missing_prices_and_split_rebase(self):
        import price_paths
        items = [dict(date="2021-12-23", close=10), dict(date="2021-12-22", close=11)]
        self.assertEqual(price_paths.weekly(items), {DATE("2021-12-20"): 10})
        with self.assertRaises(ValueError):
            price_paths.weekly(items*2)
        example = dict(ticker="A", asof="2024-05-03", closes={"A": dict(cik=3, raw=20, basis=1)})
        issuer = dict(cik=3, currency="USD", splits=[dict(date="2024-05-08", ratio=2)],
                      price_weekly=[["2024-04-29", 10], ["2024-05-06", 11]])
        end = DATE("2024-05-10")
        self.assertEqual(price_paths.prepare(example, issuer, {}, end), [100,110])
        for changes in [dict(splits=[]), dict(cik=5), dict(price_weekly=issuer["price_weekly"][:1])]:
            with self.assertRaises(ValueError):
                price_paths.prepare(example, dict(issuer, **changes), {}, end)

    def test_outcomes_cannot_change_the_as_filed_signal(self):
        import price_paths
        s = json.loads((BASE/"scripts/inflection_study.json").read_text(encoding="utf-8"))
        for r in s["examples"]:
            path = r["returns"]["path"]
            stats = price_paths.describe(path, DATE(r["quoteDate"]), DATE(s["end"]))
            self.assertEqual(stats, r["returns"])
            self.assertEqual(emerging.signal(dict(r, returns={"path": [100, 1]})), r["signal"])
            if r["filed"] == "2021-11-09":
                self.assertEqual(stats["periods"]["52"]["gain"], -65.48)
            if r["filed"] == "2023-11-03":
                self.assertNotIn("156", stats["periods"])
