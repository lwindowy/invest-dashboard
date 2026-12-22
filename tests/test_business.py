import copy
import datetime as dt
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import business_discovery as discovery
import business_freeze
import business_observations as observations
import business_products
import business_signals as gates
import business_study
import business_taxonomy as lines
import market_refresh
import market_screen
import market_sources
from test_market_screen import DAY, group

NOW = dt.date.fromisoformat(DAY)
ACC = "0000000001-26-000002"


def sample(sic="4911", n=7):
    facts, prices = group(sic, n)
    for t, row in facts.items():
        row.update(acc=ACC, fp="Q3", name=f"Sample {t} Inc.")
    return facts, prices


def panel(sic="4911", n=7):
    return dict(asof=DAY, rows=market_screen.run(*sample(sic, n), DAY))


def filing(issuer):
    p = next(x for x in lines.profiles().values() if x["ticker"] == issuer)
    return dict(
        cik=int(p["cik"]),
        t=issuer,
        name=p["issuer"],
        sic=p["sic"],
        acc=p["accession"],
        filed=p["filed"],
        family="business",
    )


class Taxonomy(unittest.TestCase):
    def test_catalog_business_model_and_scope(self):
        c, sic, feed = lines.taxonomy()
        self.assertEqual(len({x["sector"] for x in c.values()} - {lines.HOLD}), 15)
        self.assertGreaterEqual(len(c), 100)
        self.assertTrue({x["buyer"] for x in c.values() if x["buyer"]} <= discovery.BUYERS.keys())
        self.assertTrue(all(set(lst.split()) <= c.keys() for _, lst in discovery.BUYERS.values()))
        self.assertEqual(c["dram"]["peer"], c["flash"]["peer"])
        self.assertNotEqual(c["dram"]["peer"], c["equipment"]["peer"])
        self.assertEqual(sic["6199"], "unresolved")
        self.assertNotEqual(feed["Computer Hardware"], "servers")
        self.assertEqual(feed["Exchange Traded Fund"], "excluded")
        self.assertEqual(len(discovery.revision()), 22)
        for t, name in (
            ("IREN", "gpu"),
            ("RKLB", "space"),
            ("AMAT", "equipment"),
            ("LRCX", "equipment"),
            ("NVDA", "accelerator"),
            ("PLTR", "analytics"),
            ("VRT", "cooling"),
            ("MUSA", "fuelretail"),
            ("LOGI", "peripheral"),
            ("MYRG", "powerbuild"),
            ("REGN", "biotech"),
            ("NKE", "shoes"),
        ):
            with self.subTest(t=t):
                row = filing(t)
                b = lines.classify(row, dt.date.fromisoformat(row["filed"]))
                self.assertEqual((b["source"], b["id"]), ("profile", name))
                self.assertNotIn("weights", b)

    def test_profile_is_dated_and_cannot_follow_ticker_or_sector_changes(self):
        r = filing("IREN")
        filed = dt.date.fromisoformat(r["filed"])
        for item in [dict(r, cik=1), dict(r, t="ACME"), dict(r, name="Other issuer"), dict(r, sic="4911")]:
            self.assertIsNone(lines.profile(item, filed))
        for shift in (-1, 551):
            self.assertIsNone(lines.profile(r, filed + dt.timedelta(days=shift)))
        self.assertEqual(lines.classify(r, filed, feed=dict(id="capital", date=str(filed)))["id"], "gpu")
        r.update(cik=1)
        self.assertEqual(lines.classify(r, filed, feed=dict(id="capital", date=str(filed)))["id"], "unresolved")
        self.assertEqual(lines.classify(r, filed, feed=dict(id="excluded", date=str(filed)))["id"], "excluded")

    def test_industry_feed_needs_one_matching_exchange_name_and_price_and_expires(self):
        columns = "Ticker,Company Name,Industry,Close,Market Cap,Exchange\n"
        source = "A,Sample A Inc.,Solar,100,1000000000,NYQ\n"
        quotes = dict(A=dict(price=100))
        for payload in (source * 2, source.replace("100,", "80,"), source.replace("NYQ", "X")):
            out = {}
            self.assertFalse(market_sources.cross_check(columns + payload, quotes, industries=out))
            self.assertFalse(out)
        labels = {}
        self.assertEqual(market_sources.cross_check(columns + source, quotes, industries=labels)["A"], 1e9)
        r = panel()["rows"]["A"]
        obs = lines.industry_observation(r, NOW, labels, {})
        self.assertEqual(obs, dict(id="solar", date=DAY))
        prior = dict(r, business=dict(feed=obs))
        self.assertIsNone(lines.industry_observation(dict(r, name="Sample B"), NOW, labels, prior))
        self.assertIsNone(lines.industry_observation(dict(r, cik=991), NOW, {}, prior))
        self.assertIsNone(lines.industry_observation(dict(r, sic="4922"), NOW, {}, prior))
        self.assertIsNone(lines.industry_observation(dict(r, wait="scale"), NOW, labels, prior))
        for n in (-1, 91):
            self.assertIsNone(lines.industry_observation(r, NOW + dt.timedelta(days=n), {}, prior))
        self.assertEqual(lines.industry_observation(r, NOW + dt.timedelta(days=90), {}, prior), obs)
        self.assertIsNone(lines.industry_observation(r, NOW, dict(A=("DIFFERENT", "Solar")), prior))

    def test_no_residual_estimates_or_customer_industry_inference(self):
        parts = [
            dict(name="AI Cloud Services", weight=41),
            dict(name="AI Cloud Lease", weight=12),
            dict(name="Data Center", weight=29),
            dict(name="Other", weight=18),
        ]
        self.assertEqual(lines.allocation(parts), dict(gpu=53))
        self.assertEqual(
            lines.allocation([dict(name="Commercial", weight=51), dict(name="Government", weight=49)]), {}
        )
        for extra in (
            dict(name="OTHER", weight=0),
            dict(name="unmatched", weight=5),
            dict(name="X", weight=-1),
            dict(name="z", weight=float("nan")),
        ):
            self.assertFalse(lines.allocation([*parts, extra]))
        with patch.object(business_products, "evidence", return_value=dict(lines=parts)):
            self.assertEqual(lines.classify(filing("TSLA"), NOW)["id"], "gpu")
            parts[0]["weight"] = 38
            parts[3]["weight"] = 21
            b = lines.classify(filing("TSLA"), NOW)
            self.assertEqual((b["id"], b["source"]), ("ev", "profile"))
            self.assertEqual(b["weights"], dict(gpu=50))
            self.assertIn("gpu", b["related"])
            self.assertNotIn("dc", b["related"])

    def test_product_mix_is_reconciled_on_both_periods_and_one_accession(self):
        for t, names in [
            ("IREN", {"gpu", "mining"}),
            ("RKLB", {"space", "launch"}),
            ("PLTR", set()),
            ("NVDA", set()),
            ("TSLA", set()),
            ("AMD", set()),
        ]:
            with self.subTest(t=t):
                r = filing(t)
                src = business_products.products()[r["cik"]]
                r.update(
                    end=src["end"],
                    quarter=sum(x[1] for x in src["lines"]),
                    base=sum(x[2] for x in src["lines"]),
                )
                b = lines.classify(r, NOW)
                self.assertAlmostEqual(sum(x["weight"] for x in b["mix"]["lines"]), 100, places=3)
                self.assertEqual(set(b.get("weights", {})), names)
                self.assertEqual(b["source"], "revenue" if names else "profile")
                for key, value in (
                    ("acc", ACC),
                    ("base", r["base"] + 1),
                    ("quarter", r["quarter"] - 1),
                    ("end", DAY),
                    ("filed", DAY),
                    ("discrepancy", True),
                    ("partial", True),
                ):
                    self.assertIsNone(business_products.evidence(dict(r, **{key: value}), NOW))
                self.assertIsNone(business_products.evidence(r, NOW + dt.timedelta(days=200)))
                self.assertNotIn("mix", lines.classify(r, NOW, historical=True))

    def test_supplement_does_not_try_arbitrary_subsets(self):
        row = dict(cik=7, acc=ACC, quarter=90, base=70, end="2026-09-30", filed="2026-11-03")
        points = []
        for date, a, b in (("2025-09-30", 20, 50), ("2026-09-30", 50, 40)):
            points.append(("Q3", date, None, None, "Revenue", a + b))
            for label, v in (("Alpha", a), ("Beta", b)):
                points.append(
                    (
                        "Q3",
                        date,
                        business_products.OPERATING,
                        "us-gaap_OperatingSegmentsMember",
                        "Operating Segments - " + label,
                        v,
                    )
                )
        self.assertEqual(business_products.extract(row, points)["lines"], [["Alpha", 50, 20], ["Beta", 40, 50]])
        for extra in (
            [(*points[-1][:-1], 100)],
            [(*points[-1][:4], "Operating Segments - Extra", 1)],
            [("Q1", *points[-1][1:])],
        ):
            self.assertIsNone(business_products.extract(row, points + extra))
        self.assertIsNone(business_products.extract(row, points[:-1]))


class Screening(unittest.TestCase):
    def test_exact_peer_excludes_self_and_duplicate_roles(self):
        report = panel(n=6)
        original = copy.deepcopy(report["rows"])
        stats = discovery.apply(report)
        r = report["rows"]["A"]["business"]
        self.assertEqual((r["n"], r["peer"]["pe"], r["peer"]["peN"]), (5, 20, 5))
        self.assertEqual(r["lanes"], ["value", "early"])
        self.assertEqual(r["priceMetric"], "pe")
        self.assertEqual(r["priceGap"], -50)
        self.assertEqual(r["ranks"]["value"], 1)
        self.assertNotIn("A", r["peers"])
        self.assertEqual(stats["selected"], 6)
        self.assertEqual(stats["counts"]["early"], 6)
        self.assertEqual(stats["counts"]["value"], 1)
        for t, x in report["rows"].items():
            self.assertEqual({k: v for k, v in x.items() if k != "business"}, original[t])
        for cause in [
            dict(sic="4922"),
            dict(attention=["4.02"]),
            dict(wait="identity"),
            dict(partial=True),
            dict(family="finance"),
            dict(discrepancy=True),
        ]:
            with self.subTest(cause=cause):
                case = panel(n=6)
                case["rows"]["B"].update(cause)
                discovery.apply(case)
                changed = case["rows"]["A"]["business"]
                self.assertEqual(changed["n"], 4)
                self.assertNotIn("peer", changed)
                self.assertNotIn("score", changed)
                self.assertEqual(changed["checks"]["value"], "peers")
                self.assertIn("early", changed["lanes"])

    def test_peers_must_also_supply_the_specific_metric(self):
        report = panel(n=6)
        report["rows"]["B"].pop("pe")
        discovery.apply(report)
        b = report["rows"]["A"]["business"]
        self.assertEqual(b["n"], 5)
        self.assertNotIn("pe", b["peer"])
        self.assertEqual(b["checks"]["value"], "exit")
        self.assertNotIn("priceMetric", b)
        for gaps, k in (
            (dict(pe=-10, ps=-20), "pe"),
            (dict(pe=2, ps=-15), "ps"),
            (dict(pe=-3, pb=-25), "pb"),
            (dict(pe=-3, ps=-5, cashYield=1), "cashYield"),
        ):
            self.assertEqual(market_screen.discount_basis(gaps, k == "pb"), k)
        self.assertIsNone(market_screen.discount_basis(dict(ps=-20, cashYield=2), False))
        self.assertIsNone(market_screen.discount_basis(dict(pe=10.01, pb=-25), True))
        self.assertIsNone(market_screen.discount_basis(dict(pe=-9, ps=-20, cashYield=2), True))

    def test_unknown_specific_product_prevents_false_relative_price_only(self):
        report = panel("3674")
        discovery.apply(report)
        b = report["rows"]["A"]["business"]
        self.assertEqual(b["id"], "chip")
        self.assertEqual(b["n"], 0)
        self.assertNotIn("pool", b)
        self.assertEqual(b["checks"]["value"], "unclear")
        self.assertIn("early", b["lanes"])
        for sic in ("6199", "6798", "6770"):
            unknown = panel(sic)
            self.assertEqual(discovery.apply(unknown)["selected"], 0)
            self.assertIn("stop", unknown["rows"]["A"]["business"])

    def test_independent_sector_rank_and_no_score_for_other_tags(self):
        report = panel(n=12)
        for i, x in enumerate(report["rows"].values()):
            if i >= 6:
                x["sic"] = "1623"
        report["rows"]["G"].update(cap=1_000_000_000, price=100, pe=10)
        stats = discovery.apply(report)
        a, g = [report["rows"][t]["business"] for t in ("A", "G")]
        self.assertEqual(set(a["peers"]), set("BCDEF"))
        self.assertEqual(set(g["peers"]), set("HIJKL"))
        self.assertEqual(a["ranks"]["value"], 1)
        # Both lines belong to the same power sector, so the latter ranks second.
        self.assertEqual(stats["sectors"], 1)
        self.assertEqual({a["ranks"]["early"], g["ranks"]["early"]}, {1, 7})
        self.assertEqual({a["ranks"]["value"], g["ranks"]["value"]}, {1, 2})

    def test_rejected_cik_and_future_date(self):
        r = panel()
        r["rows"]["B"]["cik"] = 1
        with self.assertRaisesRegex(ValueError, "unique"):
            discovery.apply(r)
        r = panel()
        r["rows"]["B"]["filed"] = "2026-12-19"
        with self.assertRaisesRegex(ValueError, "future"):
            discovery.apply(r)
        r = panel()
        r["rows"]["B"]["t"] = "C"
        with self.assertRaisesRegex(ValueError, "identity"):
            discovery.apply(r)

    def test_finance_stresses_earnings_without_changing_sic_model(self):
        base = panel("6021")["rows"]["A"]
        row = dict(
            base,
            growth=65.0,
            prior=32.0,
            annual=24.0,
            roe=13.0,
            bookGrowth=5.5,
            capitalRatio=10,
            capitalShift=0,
        )
        peer = dict(roe=12, pe=16, growth=10, code="6021")
        before = market_screen.valuation(row, peer)
        after = market_screen.valuation(row, peer, business_line=True)
        self.assertEqual(before["growth"], after["beforeCap"])
        self.assertGreater(after["beforeCap"], 5.5)
        self.assertEqual(after["cases"][1]["growth"], 5.5)
        self.assertEqual(
            market_screen.valuation(dict(row, bookGrowth=28), peer, business_line=True)["capitalCap"], 13
        )
        self.assertNotIn("capitalCap", before)
        row.pop("roe")
        self.assertNotIn("cases", market_screen.valuation(row, peer, business_line=True))
        row.update(roe=13)
        result = dict(status="candidate", flags=[], peer=dict(roe=12, pb=1), gaps=dict(pb=0))
        self.assertEqual(gates.quality(row, result), "pass")
        for bad in (dict(roe=11), dict(bookGrowth=4.9), dict(capitalRatio=5.9), dict(capitalShift=-1.6)):
            self.assertEqual(gates.quality(dict(row, **bad), result), "financialQuality")
        self.assertEqual(gates.quality(row, dict(result, peer={})), "financialPeers")
        self.assertEqual(gates.rising(row, set(), "order"), "nonOperating")

    def test_early_demand_and_loss_guards(self):
        r = panel()["rows"]["A"]
        self.assertEqual(gates.demand_basis(r, {}, False), "repeat")
        self.assertEqual(gates.demand_basis(dict(r, up=3), {}, True), "buyer")
        self.assertEqual(gates.demand_basis(r, dict(rate=15, share=10), True), "order")
        self.assertIsNone(gates.demand_basis(dict(r, previousCash=0), dict(rate=14, share=11), False))
        self.assertEqual(gates.rising(r, set(), None), "demand")
        for change, why in (
            ({"cap": 10_000_000_001}, "sizeLimit"),
            ({"prior": 14.9}, "fast"),
            ({"improvement": -0.01}, "progress"),
            ({"perShare": 14}, "fast"),
            ({"fcf": None}, "balance"),
            ({"funding": dict(base=-1)}, "balance"),
            ({"liabilities": 90}, "balance"),
        ):
            self.assertEqual(gates.rising(dict(r, **change), set(), "repeat"), why)
        for flag in ("stock", "sbc", "dilution", "margin"):
            self.assertEqual(gates.rising(r, {flag}, "buyer"), "balance")
        loss = dict(
            r,
            net=-1e6,
            prevNet=-8e6,
            netMargin=-0.2,
            prevMargin=-2,
            opMargin=-8,
            improvement=6,
            cash=30e6,
            fcf=-10e6,
            previousCash=-20e6,
            runway=36,
        )
        self.assertEqual(gates.turnaround(loss, set()), "pass")
        self.assertEqual(gates.turnaround(dict(loss, net=1), set()), "profitable")
        self.assertEqual(gates.turnaround(dict(loss, previousCash=-10e6), set()), "cashTrend")
        self.assertEqual(gates.turnaround(dict(loss, prevMargin=-0.1), set()), "lossTrend")
        self.assertEqual(gates.turnaround(dict(loss, runway=17), set()), "balance")
        self.assertEqual(gates.turnaround(dict(loss, funding={"months": 17}), set()), "balance")
        self.assertEqual(gates.turnaround(dict(loss, improvement=4.9), set()), "nearProfit")

    def test_buyer_capex_and_independent_contract_both_required(self):
        r = panel(n=6)
        supplier = r["rows"]["A"]
        supplier.update(sic="1623")
        order = dict(
            rate=30,
            growth=25,
            now=50e6,
            acc=ACC,
            end=supplier["end"],
            filed=supplier["filed"],
            previous="2025-09-30",
        )
        supplier["evidence"] = dict(order=order)
        for x in r["rows"].values():
            x.update(capexBase=x["capex"] * 0.75)
        for key, value in (
            ("acc", None),
            ("acc", "0000000001-26-000003"),
            ("filed", "2026-12-22"),
            ("end", "2026-03-31"),
            ("previous", "2025-09-10"),
            ("previous", None),
        ):
            item = dict(supplier, evidence=dict(order=dict(order, **{key: value})))
            self.assertFalse(gates.contract(item, NOW))
        discovery.apply(r)
        channel = r["business"]["buyers"]["grid"]
        self.assertEqual(channel["n"], 5)
        self.assertEqual(channel["phase"], "expanding")
        self.assertFalse(any(x["t"] == "A" for x in channel["members"]))
        self.assertEqual(supplier["business"]["checks"]["supply"], "pass")
        order["rate"] = 29.99
        discovery.apply(r)
        self.assertEqual(supplier["business"]["checks"]["supply"], "orderLead")
        order["rate"] = 30
        order.pop("growth")
        discovery.apply(r)
        self.assertEqual(supplier["business"]["checks"]["supply"], "orderLead")
        supplier.pop("evidence")
        discovery.apply(r)
        self.assertEqual(supplier["business"]["checks"]["supply"], "contracts")
        r["rows"]["B"].update(partial=True)
        discovery.apply(r)
        self.assertEqual(supplier["business"]["checks"]["supply"], "buyerSample")
        self.assertEqual(gates.supply(supplier, set(), {}, {}), "noBuyer")
        self.assertEqual(gates.supply(supplier, set(), {}, {"phase": "mixed"}), "downstream")


class History(unittest.TestCase):
    def test_archived_decisions_see_no_live_data_or_future_filing(self):
        rows = panel()["rows"]
        for r in rows.values():
            r.update(
                business=dict(id="gpu", profile="current"),
                evidence=dict(order="later", division="future"),
                flags=["debt"],
                status="candidate",
                industry="current",
                score=100,
            )
        reports = [dict(day=DAY, obs=list(rows.values()))]
        inputs = [dict(x) for x in rows.values()]
        with (
            patch.object(lines, "profiles", side_effect=AssertionError),
            patch.object(business_products, "products", side_effect=AssertionError),
        ):
            checked = list(business_freeze.before(reports, inputs))[0]
        self.assertEqual(checked["summary"]["counts"]["supply"], 0)
        self.assertTrue(all("supply" not in (x["checks"] or {}) for x in checked["decisions"]))
        self.assertTrue(all(x["line"] == "power" for x in checked["decisions"]))
        self.assertFalse(
            set(business_freeze.FIELDS)
            & {"evidence", "profile", "feed", "business", "status", "priceOutcome", "rank"}
        )
        future = dict(inputs[0], filed="2026-12-29")
        self.assertEqual(list(business_freeze.before(reports, inputs + [future]))[0], checked)
        with self.assertRaises(ValueError):
            list(business_freeze.before(reports, [*inputs[1:], future]))
        with self.assertRaises(ValueError):
            list(business_freeze.before([*reports, *reports], inputs))

    def test_only_same_filing_can_join_and_changed_file_cannot_run(self):
        r = panel()["rows"]["A"]
        choice = dict(r, day=DAY, status="candidate", rank=1)
        prior = dict(r, line="power", checks=None, reason="basis", lanes=[], n=None)
        self.assertTrue(business_study.join({(DAY, 1): prior}, choice)["original"])
        for k, v in (
            ("t", "X"),
            ("cik", 8),
            ("day", "2026-12-21"),
            ("acc", ACC + "0"),
            ("sic", "7372"),
            ("filed", DAY),
        ):
            with self.assertRaises(ValueError):
                business_study.join({(DAY, 1): prior}, dict(choice, **{k: v}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.gz"
            path.write_bytes(gzip.compress(b"{}\n"))
            with self.assertRaisesRegex(ValueError, "unverified"):
                business_study.decisions(path)

    def test_mature_missing_delistings_and_firsts_are_not_discarded(self):
        s = business_study.summarize
        rows = [
            dict(day=DAY, cik=k, m36=v)
            for k, v in enumerate(([10, -6], [-100, -100, "cancel"], [400, -21, "cash"], "terms"))
        ]
        bench = {DAY: dict(spy=12)}
        r = s(rows, "m36", bench)
        self.assertEqual(
            [r[k] for k in ("n", "known", "mean", "median", "loss", "half", "five", "floor", "wins")],
            [4, 3, 103.333, 10, 1, 1, 1, 52.5, 1],
        )
        self.assertEqual(r["paths"], dict(close=1, cancel=1, cash=1, terms=1))
        for v in (None, [False], [-101, -86], "unknown", [100, 0, "ticker"]):
            with self.assertRaises(ValueError):
                s([dict(rows[0], m36=v)], "m36", bench)
        one = s([rows[3]], "m36", bench)
        self.assertIsNone(one["mean"])
        self.assertEqual(one["floor"], -100)

    def test_committed_studies_match_original_outcomes_and_exact_groups(self):
        src = lines.CONFIG.parent / "site" / "studies"
        report = json.loads((src / "business-validation.json").read_bytes())
        self.assertEqual(report["decisions"], business_study.DECISIONS)
        for era, n, raw, summary in (
            ("recent", 18463, "records", "validation"),
            ("older", 2898, "vintage-records", "vintages"),
        ):
            data = json.loads((src / f"business-{era}.json").read_bytes())
            self.assertEqual(data["decisions"], report["decisions"])
            self.assertEqual(len(data["rows"]), n)
            r = business_study.read(src, raw)
            original = business_study.read(src, summary)
            rows = []
            for x, v in zip(data["rows"], r["rows"], strict=True):
                b = dict(zip(data["fields"], x, strict=True))
                a = dict(zip(r["columns"], v, strict=True))
                self.assertEqual({f: b[f] for f in a.keys() & b.keys()}, {f: a[f] for f in a.keys() & b.keys()})
                self.assertEqual(b["original"], a["rank"] is not None)
                self.assertIn(b["line"], report["catalog"])
                self.assertLessEqual(b["filed"], b["day"])
                b["lanes"] = (
                    [k for k, z in zip(business_study.LANES, b["checks"]) if z == "pass"]
                    if isinstance(b["checks"], list)
                    else []
                )
                self.assertNotIn("supply", b["lanes"])
                rows.append(b)
            for month, h in report["studies"][era]["periods"].items():
                self.assertEqual(business_study.horizon(rows, month, original["horizons"][month]), h)
                self.assertGreater(h["groups"]["all"]["n"], h["groups"]["all"]["known"])
                self.assertLessEqual(h["first"]["any"]["n"], h["groups"]["any"]["n"])


class Forward(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / market_refresh.FILENAME
        facts, prices = sample()
        prices.update(SPY={"price": 591}, QQQ={"price": 464})
        self.accounts = Mock(return_value=dict(facts=facts, revision="a" * 40, excluded={}, day=DAY))
        self.prices = Mock(return_value=dict(day=DAY, quotes=prices))
        self.initial = self.publish({}, "2026-12-18T18:02:00-05:00")
        self.meta = self.initial["marketResearch"]
        self.assertNotIn("failed", self.meta)
        self.assertIn("businessBase", self.meta)

    def publish(self, previous, time):
        data = dict(generated_at=time)
        market_refresh.publish(
            data, previous, {}, self.root, self.path, accounts=self.accounts, prices=self.prices
        )
        market_refresh.verify(self.root, previous, data)
        return data

    def test_first_month_is_fixed_and_ticker_reuse_never_becomes_a_return(self):
        old = self.meta["businessLedger"]["2026-12"]
        self.assertEqual(old["expected"], "2026-12-21")
        self.assertEqual(len(old["selected"]), 7)
        self.assertFalse(self.meta["businessChanges"])
        self.assertEqual(old["selected"][0]["lanes"], ["value", "early"])
        self.assertEqual(old["selected"][0]["priceMetric"], "pe")
        self.prices.return_value["day"] = "2026-12-21"
        self.prices.return_value["quotes"]["A"]["price"] = 240
        self.accounts.return_value.update(day="2026-12-21")
        self.accounts.return_value["facts"]["B"].update(cik=555)
        new = self.publish(self.initial, "2026-12-21T17:20:00-05:00")
        meta = new["marketResearch"]
        follow = meta["businessLedger"]["2026-12"]
        self.assertEqual(follow["selected"], old["selected"])
        self.assertNotIn("start", old["positions"]["A"])
        self.assertEqual(follow["positions"]["A"]["entry"], 240)
        self.assertFalse(follow["positions"]["A"]["gain"])
        self.assertNotIn("entry", follow["positions"]["B"])
        self.assertEqual(follow["positions"]["B"]["stop"], "identity")
        event = next(x for x in meta["businessChanges"] if x["t"] == "A")
        self.assertEqual(event["after"], ["early"])
        checks = market_refresh.read_cache(self.path, meta)["rows"]["A"]["business"]["checks"]
        self.assertEqual(event["lost"], {"value": checks["value"]})
        self.assertFalse(any(x["t"] == "B" for x in meta["businessChanges"]))
        self.assertEqual(
            new["marketResearch"], self.publish(new, "2026-12-21T17:55:00-05:00")["marketResearch"]
        )
        follow["selected"][0]["lanes"].clear()
        with self.assertRaises(ValueError):
            market_refresh.verify(self.root, self.initial, new)

    def test_lag_outage_missing_panel_and_recovery_preserve_positions(self):
        lag = self.publish(self.initial, "2026-12-21T19:12:00-05:00")
        self.assertTrue(lag["marketResearch"]["lag"])
        self.prices.side_effect = TimeoutError()
        self.path.write_bytes(b"broken")
        failed = self.publish(lag, "2026-12-22T07:12:00-05:00")
        self.assertTrue(failed["marketResearch"]["failed"])
        self.assertNotIn("digest", failed["marketResearch"])
        for f in observations.FIELDS:
            for value in (lag, failed):
                self.assertEqual(value["marketResearch"][f], self.meta[f])
        bad = copy.deepcopy(failed)
        bad["marketResearch"]["businessChanges"].append({"day": DAY})
        with self.assertRaises(ValueError):
            market_refresh.verify(self.root, lag, bad)
        self.prices.side_effect = None
        self.prices.return_value["day"] = "2026-12-21"
        self.accounts.return_value["day"] = "2026-12-21"
        ok = self.publish(failed, "2026-12-22T12:27:00-05:00")
        self.assertNotIn("failed", ok["marketResearch"])
        self.assertEqual(
            ok["marketResearch"]["businessLedger"]["2026-12"]["positions"]["A"]["start"], "2026-12-21"
        )
        self.assertFalse(ok["marketResearch"]["businessChanges"])

    def test_warm_old_snapshot_gains_labels_without_backfilled_returns(self):
        old = copy.deepcopy(self.initial)
        meta = old["marketResearch"]
        original = market_refresh.read_cache(self.path, meta)
        original.pop("business")
        for row in original["rows"].values():
            row.pop("business")
        for name in ("business", *observations.FIELDS):
            meta.pop(name)
        meta.update(market_refresh.publish_files(self.root, original))
        result = self.publish(old, "2026-12-18T18:37:00-05:00")
        upgraded = result["marketResearch"]
        self.assertEqual(upgraded["business"], self.meta["business"])
        self.assertEqual(meta["ledger"], upgraded["ledger"])
        self.assertFalse(set(observations.FIELDS) & upgraded.keys())
        self.assertEqual(self.prices.call_count, 1)
        self.assertEqual(self.accounts.call_count, 1)
        self.prices.return_value["day"] = "2026-12-21"
        ok = self.publish(result, "2026-12-21T18:30:00-05:00")
        self.assertEqual(ok["marketResearch"]["businessLedger"]["2026-12"]["observed"], "2026-12-21")
        self.assertEqual(ok["marketResearch"]["businessChanges"], [])

    def test_revision_rollover_does_not_generate_artificial_moves(self):
        events = [dict(day=DAY, t="C", cik=3, before=[], after=["early"])]
        self.meta["businessChanges"] = list(events)
        with patch.object(discovery, "revision", return_value="2-new"):
            m = self.publish(self.initial, "2026-12-18T18:42:00-05:00")
            new = m["marketResearch"]
            self.assertEqual(new["businessBase"], self.meta["businessBase"])
            self.assertNotEqual(new["businessRevision"], "2-new")
            self.assertEqual(market_refresh.read_cache(self.path, new)["business"]["revision"], "2-new")
            self.prices.return_value["day"] = "2026-12-21"
            self.prices.return_value["quotes"]["A"]["price"] = 240
            later = self.publish(m, "2026-12-21T17:20:00-05:00")["marketResearch"]
            self.assertEqual(later["businessRevision"], "2-new")
            self.assertNotEqual(later["businessBase"], self.meta["businessBase"])
            self.assertEqual(later["businessChanges"], events)

    def test_loss_of_source_is_distinct_from_a_financial_rejection(self):
        before = {"A": [1, "bank", ["value"], ACC]}
        events = observations.changes(before, {}, [], DAY, {})
        self.assertEqual(events[0]["lost"], {"value": "absent"})
        self.assertEqual(observations.changes(before, {}, events, DAY, {}), events)
        self.assertEqual(observations.changes(before, {}, [], DAY, {"A": {"cik": 2}}), [])

    def test_tamper_after_rehash_rejected(self):
        report = market_refresh.read_cache(self.path, self.meta)
        report["rows"]["A"]["business"]["ranks"]["value"] = 7
        self.meta.update(market_refresh.publish_files(self.root, report))
        with self.assertRaisesRegex(ValueError, "근거"):
            market_refresh.verify(self.root, {}, self.initial)
        self.assertEqual(discovery.apply(report), self.meta["business"])
        self.meta.update(market_refresh.publish_files(self.root, report))
        self.meta["businessBase"]["A"][2].clear()
        with self.assertRaisesRegex(ValueError, "변경 기록"):
            market_refresh.verify(self.root, {}, self.initial)
