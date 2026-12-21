import datetime as dt
import unittest

import market_basis as metrics
import market_screen as screen
import market_sources as sources
from return_bridge import project

DAY = "2026-12-18"


def fixture(idx=0, sic="3674"):
    qs = []
    for i, end in enumerate(
        (
            "2024-12-31",
            "2025-03-31",
            "2025-06-30",
            "2025-09-30",
            "2025-12-31",
            "2026-03-31",
            "2026-06-30",
            "2026-09-30",
        )
    ):
        sales = 100_000_000 if i < 4 else 125_000_000
        qs.append(
            dict(
                end=end,
                revenue=sales,
                op_income=sales * 0.25,
                net_income=sales * 0.2,
                shares_diluted=10_000_000,
                total_assets=900_000_000,
                equity=600_000_000,
                current_assets=300_000_000,
                current_liabilities=150_000_000,
                total_liabilities=300_000_000,
                ocf=sales * 0.22,
                capex=sales * 0.02,
                sbc=1_000_000,
                gross_profit=sales * 0.5,
            )
        )
    data = metrics.basis(sic, qs)
    t = chr(65 + idx)
    return dict(t=t, cik=idx + 1, sic=sic, matched=True, filed="2026-11-04", **data)


def group(sic="3674", n=7):
    facts = {r["t"]: r for r in [fixture(i, sic) for i in range(n)]}
    quotes = {t: dict(price=100 if t == "A" else 200, dollars=1e6) for t in facts}
    return facts, quotes


class MarketRules(unittest.TestCase):
    def test_quarter_gaps_and_unavailable_fields(self):
        points = [
            dict(end=end, revenue=200, shares_diluted=25)
            for end in ("2024-12-31", "2025-03-31", "2025-06-30", "2025-12-31", "2026-03-31")
        ]
        row = metrics.basis("3674", points)
        self.assertEqual(row["quarters"], 2)
        for k in ("growth", "prior", "sales", "fcf", "dilution"):
            self.assertNotIn(k, row)
        self.assertEqual(metrics.change(0, 12), -100)
        self.assertIsNone(metrics.change(4, -12))
        self.assertIsNone(metrics.divide(False, 3))

    def test_concurrent_peers_and_relative_growth(self):
        f, q = group()
        r = screen.run(f, q, DAY)["A"]
        self.assertEqual(r["status"], "candidate")
        self.assertEqual((r["peer"]["pe"], r["peer"]["n"], r["gaps"]["pe"]), (20, 6, -50))
        self.assertEqual(r["slot"], 1)
        z = r["model"]["cases"][1]
        self.assertGreater(z["gap"], 0)
        self.assertEqual(z["multiple"], 12.5)
        self.assertLess(z["growth"], r["growth"])
        self.assertNotIn("cap", f["A"])
        q["A"]["price"] = 230
        r = screen.run(f, q, DAY)["A"]
        self.assertEqual(r["reason"], "relative")
        self.assertEqual(r["peer"]["pe"], 20)

    def test_cannot_promote_with_later_or_ambiguous_records(self):
        f, q = group(n=6)
        f["F"]["filed"] = "2026-12-19"
        res = screen.run(f, q, DAY)
        self.assertEqual(res["A"]["reason"], "peers")
        self.assertEqual(res["F"]["reason"], "filing")
        f["F"]["cik"] = f["A"]["cik"]
        with self.assertRaises(ValueError):
            screen.run(f, q, DAY)

    def test_missing_evidence_and_danger_cases(self):
        for broken, expected in [
            ({"dilution": 45}, "scale"),
            ({"shares": None}, "shares"),
            ({"perShare": None}, "history"),
            ({"rechecked": True}, "scale"),
            ({"matched": False}, "identity"),
            ({"dilution": 15}, "quality"),
            ({"receivables": 60}, "quality"),
            ({"net": -1}, "loss"),
            ({"fcf": -100}, "quality"),
        ]:
            with self.subTest(broken=broken):
                f, q = group()
                f["A"].update(broken)
                r = screen.run(f, q, DAY)["A"]
                self.assertNotIn("slot", r)
                self.assertEqual(r["reason"], expected)
        f, q = group()
        f["A"].pop("fcf")
        before = screen.run(f, q, DAY)["A"]
        self.assertEqual(before["status"], "hold")
        self.assertLess(before["coverage"], 100)

    def test_banks_reits_and_ambiguous_sics(self):
        for sic, reason in (("6021", "passed"), ("6798", "reit"), ("6199", "mixed")):
            r = screen.run(*group(sic), DAY)["A"]
            self.assertEqual(r["reason"], reason)
            if sic == "6021":
                self.assertIn("pb", r["peer"])
                self.assertNotIn("ps", r["peer"])
                self.assertNotIn("cashYield", r["peer"])

    def test_no_future_and_no_ticker_bonus(self):
        f, q = group()
        before = screen.run(f, q, DAY)["A"]
        f["NVDA"] = dict(f.pop("A"), t="NVDA", future=5000)
        q["NVDA"] = dict(q.pop("A"), forward=8)
        after = screen.run(f, q, DAY)["NVDA"]
        for k in ("status", "slot", "score", "coverage", "tags", "model", "flags"):
            self.assertEqual(before[k], after[k])

    def test_diversified_tracking_leaves_empty_slots(self):
        rows = [dict(cik=i, score=65 + i, coverage=80, industry=str(i % 3)) for i in range(20)]
        screen.rank(rows)
        self.assertEqual(sum("slot" in r for r in rows), 6)
        self.assertEqual(rows[-1]["slot"], 1)
        self.assertEqual(rows[0]["rank"], 20)

    def test_price_reader_requires_date_and_unique_symbols(self):
        day = dt.date.fromisoformat(DAY)
        rows = [dict(T=t, t=1797580800000, c=4, o=3, l=1, h=6, v=100) for t in ("SPY", "QQQ", "XYZ", "XYZ")]
        payload = dict(status="OK", resultsCount=len(rows), results=rows)
        self.assertEqual(set(sources.daily(payload, day, minimum=2)), {"SPY", "QQQ"})
        with self.assertRaises(ValueError):
            sources.daily(payload, day - dt.timedelta(days=1), minimum=2)
        csv = "Ticker,Exchange,Market Cap,Close\nX,NMS,10000000,4\nY,NMS,10000000,4\nX,NMS,1,1\n"
        self.assertEqual(sources.cross_check(csv, {"X": {"price": 4}, "Y": {"price": 3}}), {})

    def test_annual_reward_and_hurdle(self):
        a = dict(start=30, mode="profit", multiple=25, growth=40, price=100, dilution=3)
        z = project(**a)
        self.assertAlmostEqual(z["need"], 25.87190752)
        self.assertAlmostEqual(z["exit"], 209.26239277)
        self.assertIsNone(project(**dict(a, dilution=-100)))
        z = project(**dict(a, mode="margin", margin=0))
        self.assertNotIn("exit", z)
        self.assertGreater(z["needMargin"], 0)
