import datetime as dt
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import market_five as prices
import market_vintages as vintage
import numpy as np


class EarlyValidation(unittest.TestCase):
    def test_each_dated_file_is_required_and_ambiguous_listings_are_not_used(self):
        registry = vintage.registry("one\t1\nabc\t2\nABD\t2\nZZZ\t3\nzzz\t4\nA-B\t5")
        self.assertEqual(registry, {1: "ONE"})
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            source = vintage.DIRECTORIES["2020-11-13"]
            (p / source[0]).write_text("one\t1\n")
            with self.assertRaisesRegex(ValueError, "wrong vintage"):
                vintage.content(p, source)
            wrong = p / "wrong.gz"
            wrong.write_bytes(gzip.compress(b'{"day":"2020-12-17"}'))
            with self.assertRaisesRegex(ValueError, "frozen"):
                prices.frozen(wrong)

    def test_original_price_volume_and_cap_have_to_be_available_together(self):
        line = 'A,"Example, Inc.",$40.41,1,3%,500000000.00,USA,1972,35000,Example,Sector\n'
        raw = line + line.replace("A,", "D,") * 2 + line.replace("A,", "B,").replace("35000", "NA")
        raw += line.replace("A,", "C,").replace("500000000.00", "NaN")
        raw += line.replace("A,", "E,").replace("$40.41", "0")
        self.assertEqual(vintage.sheet(raw), {"A": dict(price=40.41, dollars=1414350, market=500e6)})
        with self.assertRaises(ValueError):
            vintage.sheet("A,USD,10")

    def test_cash_bridge_does_not_borrow_another_year_issuer_or_future_annual(self):
        q = dict(
            cik=7, fp="Q3", ending=dt.date(2020, 9, 30), submitted=dt.date(2020, 11, 4), v11_3_0=25, v11_3_1=15
        )
        a = dict(cik=7, fp="FY", ending=dt.date(2019, 12, 31), submitted=dt.date(2020, 2, 6), v11_4_0=60)
        self.assertEqual(vintage.trailing_cash(q, a, 11), 70)
        self.assertEqual(vintage.trailing_cash(a, None, 11), 60)
        self.assertIsNone(vintage.trailing_cash(dict(q, v11_3_1=None), a, 11))
        for past in [
            None,
            dict(a, submitted=q["submitted"]),
            dict(a, ending=q["ending"]),
            dict(a, cik=8),
            dict(a, fp="Q2"),
            dict(a, v11_4_0=None),
        ]:
            self.assertIsNone(vintage.trailing_cash(q, past, 11))
        r = dict(family="business", quarters=5, ocf=12, net=14, sales=100, cash=14)
        self.assertNotIn("fcf", vintage.supplement(r, dict(capex=-2)))
        complete = vintage.supplement(r, dict(ocf=20, capex=19, sbc=1))
        self.assertEqual((complete["fcf"], complete["runway"], complete["afterSbc"]), (-7, 24, -8))
        self.assertEqual(complete["cashSupplement"], ["capex", "sbc"])
        self.assertNotIn("fcf", r)
        self.assertNotIn("fcf", vintage.supplement(dict(r, quarters=3), dict(capex=1)))

    def test_overlap_and_same_day_validation_account_for_prior_split(self):
        close = np.array([5.0, 10.0, 11.0])
        last = prices.ANCHOR
        old = {"2021-03-05": 80.0, last: 100.0}
        extended = prices.splice(old, ["2021-03-05", "2021-03-08"], close, 1, 10.0)
        np.testing.assert_equal(extended, np.array([8.0, 0.0, 10.0, 11.0]))
        self.assertIsNone(prices.splice(old, [], close, 1, 5))
        self.assertIsNone(prices.splice({}, [], close, 1, 10))
        for a, b, want in [(125.0, 500.0, True), (125.0, 12.5, True), (123.0, 120.0, False), (0.0, 5.0, False)]:
            self.assertEqual(prices.identity(a, b), want)
        engine = SimpleNamespace(
            market=SimpleNamespace(close={"XY": np.array([12.5, 13.0, 14.0])}, units={"XY": 10}),
            result=lambda row, i, end: dict(gain=100 * (14 / 13 - 1)),
        )
        row = dict(t="XY", price=500.0)
        start, z = prices.track(row, engine, 0, 2)
        self.assertEqual(start, 520)
        self.assertAlmostEqual(z["gain"], 7.6923, places=4)
        self.assertEqual(prices.track(dict(row, t="XZ"), engine, 0, 2)[1]["status"], "unlinked")
        self.assertEqual(prices.track(dict(row, price=133.0), engine, 0, 2)[1]["status"], "basis")
        engine.market.close["XY"][1] = 0
        self.assertEqual(prices.track(row, engine, 0, 2)[1]["status"], "entry")

    def test_released_earlier_sample_keeps_every_start_and_calendar(self):
        base = Path(__file__).resolve().parents[1] / "site" / "studies"
        report = json.loads((base / "market-vintages.json").read_bytes())
        log = json.loads((base / "market-vintage-records.json").read_bytes())
        self.assertEqual(log["vintage"], report["vintage"])
        self.assertEqual(report["vintage"], prices.FINGERPRINT)
        self.assertEqual(set(report["horizons"]), {"36", "60"})
        self.assertEqual([x["day"] for x in report["coverage"]], list(vintage.SHEETS))
        for h in report["horizons"].values():
            self.assertEqual(h["groups"]["all"]["n"], len(log["rows"]))
            self.assertEqual(sum(h["outcomes"].values()), len(log["rows"]))
            self.assertEqual(
                [p["start"] for p in h["series"]], ["2020-12-18", "2021-03-08", "2021-05-17", "2021-08-31"]
            )
            self.assertGreater(h["outcomes"]["unlinked"], 0)
            self.assertGreater(h["groups"]["all"]["known"], 2000)
            self.assertGreater(h["groups"]["all"]["exits"], 50)
