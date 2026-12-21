import unittest

from market_recovery import all_known, profile
from market_recovery_inputs import snapshot


def loss(**changes):
    return dict(
        dict(
            cik=1,
            acc="A",
            filed="2022-02-01",
            reason="loss",
            family="business",
            net=-1,
            growth=8,
            perShare=5,
            opMargin=-10,
            improvement=3,
            fcf=-30,
            runway=24,
            dilution=10,
            liabilities=85,
            ps=2,
            peer=dict(ps=2, psN=5, code="0321"),
        ),
        **changes,
    )


class BeforeProfit(unittest.TestCase):
    def test_keep_loss_context_without_reclassifying_it_as_undervalued(self):
        for change in (
            dict(net=1),
            dict(net=None),
            dict(reason="mixed"),
            dict(wait="shares"),
            dict(family="finance"),
            dict(discrepancy=True),
            dict(partial="noSales"),
            dict(attention=["4.02"]),
            dict(attention=["1.03"]),
        ):
            self.assertIsNone(profile(loss(**change)))
        self.assertEqual(profile(loss(net=0))["level"], 3)
        self.assertEqual(profile(loss())["level"], 3)
        self.assertTrue(all_known(True, True))
        self.assertFalse(all_known(False, None))
        self.assertIsNone(all_known(True, None))

    def test_nested_operating_funding_and_price_checks_never_impute_missing_values(self):
        for change in (
            dict(growth=7.99),
            dict(perShare=4.999),
            dict(opMargin=0, improvement=2.9999),
            dict(improvement=None),
        ):
            self.assertEqual(profile(loss(**change))["level"], 0)
        for change in (
            dict(fcf=None),
            dict(runway=23.999),
            dict(runway=None),
            dict(dilution=10.01),
            dict(liabilities=86),
            dict(liabilities=None),
        ):
            self.assertEqual(profile(loss(**change))["level"], 1)
        for change in (
            dict(ps=2.001),
            dict(ps=0),
            dict(peer=dict(ps=2, psN=4, code="03")),
            dict(peer=dict(ps=2, psN=5, code="sector")),
        ):
            self.assertEqual(profile(loss(**change))["level"], 2)
        self.assertNotIn("funds", profile(loss(runway=None)))
        self.assertFalse(profile(loss(runway=23))["funds"])
        self.assertNotIn("price", profile(loss(peer={})))
        self.assertTrue(profile(loss(fcf=0, runway=None))["funds"])
        self.assertTrue(profile(loss(opMargin=0.1, improvement=None))["margin"])

    def test_snapshots_ignore_eventual_price_and_income(self):
        def freeze(r):
            return snapshot([dict(day="2022-02-01", obs=[r])])

        self.assertEqual(
            freeze(loss()), freeze(loss(m36=[300, -20], observed={"status": "negative"}, name="X"))
        )
        with self.assertRaises(ValueError):
            freeze(loss(filed="2022-02-02"))
