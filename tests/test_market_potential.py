import unittest

import market_potential as model
import market_screen
import market_summary as report
from test_market_screen import DAY, group


class PriceOfGrowth(unittest.TestCase):
    def setUp(self):
        self.r = dict(
            cik=42,
            price=10,
            cap=1e9,
            family="business",
            sales=500e6,
            net=-5e6,
            dilution=3,
            sic="3674",
            peer=dict(code="367", pe=25, peN=6),
            growth=25,
            prior=15,
            perShare=20,
            improvement=5,
            opMargin=-5,
            liabilities=43,
            fcf=5,
        )

    def test_loss_to_profit_has_a_level_hurdle_and_never_a_negative_pe(self):
        result = model.terms(self.r)
        expected = 100 * 2 * (1.15 * 1.03) ** 3 / 25
        self.assertAlmostEqual(result["need"], expected, places=5)
        self.assertEqual(result["unit"], "sales")
        self.assertEqual(model.realized(self.r, dict(self.r, net=-50e6)), -10)
        self.assertIsNone(model.realized(self.r, dict(self.r, cik=9)))
        self.assertIsNone(model.realized(self.r, dict(self.r, family="finance")))
        for drop in (
            dict(wait="filing"),
            dict(reason="notice"),
            dict(sic="6199"),
            dict(peer=dict(code="36", pe=25, peN=4)),
            dict(peer=dict(code="sector", pe=25, peN=30)),
            dict(price=0),
            dict(cap=-1),
            dict(sales=0),
            dict(family="reit"),
        ):
            self.assertIsNone(model.terms(dict(self.r, **drop)))
        self.assertEqual(model.terms(dict(self.r, pe=10))["multiple"], 12.5)
        self.assertEqual(model.terms(dict(self.r, dilution=-10))["dilution"], 0)

    def test_uses_current_book_equity_for_finance(self):
        f = dict(
            self.r,
            family="finance",
            equity=1e9,
            sales=0,
            bookGrowth=2,
            capitalRatio=6,
            roe=8,
            net=70e6,
            sic="6022",
        )
        self.assertTrue(model.signal(f))
        self.assertFalse(model.signal(dict(f, capitalRatio=4)))
        self.assertEqual(model.realized(f, dict(f, net=-40e6)), -4)
        self.assertEqual(model.terms(f)["multiple"], 22)
        self.assertEqual(model.terms(f)["unit"], "equity")

    def test_price_median_and_missing_outcomes_with_lower_bound(self):
        observed = model.comparison(self.r, [20] * 10 + [-5] * 20 + [None] * 10)
        self.assertEqual((observed["n"], observed["known"], observed["negative"]), (40, 30, 20))
        self.assertTrue(observed["supported"])
        self.assertNotIn("price", observed)
        sparse = model.comparison(self.r, [20] * 10 + [-5] * 20 + [None] * 16)
        self.assertFalse(sparse["supported"])
        for values in ([20] * 19, [20] * 20 + [None] * 14):
            self.assertNotIn("supported", model.comparison(self.r, values))
        base = model.comparison(self.r, [20] * 20)
        self.assertAlmostEqual(base["price"], 10 * 20 / base["need"], places=4)
        self.assertEqual(model.stage(self.r, base), "pass")
        self.assertEqual(model.stage(dict(self.r, fcf=-25, runway=24), base), "pass")
        self.assertEqual(model.stage(dict(self.r, fcf=-25, runway=23.99), base), "risk")
        for mod in (
            dict(growth=14.99),
            dict(prior=9.99),
            dict(dilution=10.1),
            dict(perShare=9.99),
            dict(improvement=2.99),
            dict(reason="mixed"),
        ):
            self.assertIsNone(model.stage(dict(self.r, **mod), base))
        self.assertEqual(model.stage(self.r, {}), "unknown")
        self.assertEqual(model.stage(dict(self.r, fcf=0), base), "cash")
        self.assertEqual(model.stage(self.r, sparse), "price")

    def test_per_hundred_equivalent_to_the_existing_profitable_scenario(self):
        facts, quotes = group()
        r = market_screen.run(facts, quotes, DAY)["A"]
        x = model.terms(r)
        case = r["model"]["cases"][1]
        self.assertAlmostEqual(x["need"], 100 * r["net"] / r["sales"] * (1 + case["need"] / 100) ** 3, places=2)

    def test_price_business_and_overlap_have_distinct_denominators(self):
        def row(gain, actual, rank=False):
            r = dict(self.r)
            if rank:
                r.update(rank=12)
            return dict(
                r=r,
                day=DAY,
                step="pass",
                SPY=10,
                QQQ=15,
                reference=dict(scale=dict(need=10)),
                observed=dict(scale=actual),
                z=dict(gain=gain, status="close") if gain is not None else dict(status="absent"),
            )

        rows = [row(600, 12, True), row(60, -10), row(0, 10), row(-80, 5), row(None, 20), row(1, None)]
        x = report.price_check(rows)
        self.assertEqual(x["union"]["prices"]["n"], 6)
        self.assertEqual(x["increment"]["prices"]["n"], 5)
        self.assertEqual(x["passed"]["prices"]["known"], 5)
        self.assertEqual(x["passed"]["linked"], 5)
        self.assertEqual(x["passed"]["joint"], 4)
        for k in ("both", "onlyPrice", "onlyIncome", "neither"):
            self.assertEqual(x["passed"][k], 1)
