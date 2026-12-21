import datetime as dt
import json
import unittest
from pathlib import Path

import market_continuity as mt
import numpy as np

ROOT = Path(__file__).resolve().parents[1] / "site/studies"


class Transitions(unittest.TestCase):
    def test_strict_common_stock_exchange_terms(self):
        item = {
            "payment": "stock",
            "terms": "0.752 shares of Patterson-UTI common stock",
            "form25_date": "2023-09-01",
            "closed": "2023-09-01",
            "announced": "2023-02-01",
            "form25_url": "https://www.sec.gov/Archives/edgar/data/1688476/000087666123000694/",
        }
        pkg = mt.package(item)
        self.assertEqual((pkg["other"], pkg["issuer"], pkg["ratio"], pkg["cash"]), ("PTEN", 889900, 0.752, 0))
        item.update(
            payment="cash_and_stock", terms="$133.00 in cash and 0.4506 shares of Entegris common stock"
        )
        self.assertEqual(mt.package(item)["cash"], 133)
        for alternative in [
            dict(payment="cash"),
            dict(form25_date="2022-09-01"),
            dict(announced="2024-08-30"),
            dict(terms=item["terms"] + " plus warrants"),
            dict(terms=item["terms"].replace("Entegris", "XYZ")),
            dict(terms=item["terms"].replace("0.4506", "0")),
            dict(closed=""),
        ]:
            self.assertIsNone(mt.package({**item, **alternative}))

    def test_no_gap_no_overlap_or_ticker_reuse_in_confirmation_window(self):
        days = [str(dt.date(2021, 1, 1) + dt.timedelta(days=i)) for i in range(90)]
        old = np.zeros(90)
        old[:40] = 20
        old[85:] = 7
        new = np.zeros(90)
        new[40:] = 21
        self.assertEqual(mt.switch_day(days, old, new, days[31], days[46]), 40)
        self.assertIsNone(mt.switch_day(days, old, new, days[49], days[65]))
        for old_day, new_day in ((42, None), (None, 35), (40, None), (None, 39)):
            a, b = old.copy(), new.copy()
            if old_day is not None:
                a[old_day] = 10
            if new_day is not None:
                b[new_day] = 10
            self.assertIsNone(mt.switch_day(days, a, b, days[31], days[46]))
        for v in (0, 10, 26):
            new[40] = v
            self.assertIsNone(mt.switch_day(days, old, new, days[31], days[46]))

    def test_require_diluted_shares_and_multiple_confirmations(self):
        r = {"t": "AAA", "filed": "2020-01-15", "acc": "a"}
        history = [("2020-04-15", "BBB", "b"), ("2020-07-15", "BBB", "c")]
        end = "2020-10-15"
        shares = dict(a=90, b=100, c=110)
        self.assertIsNotNone(mt.switch_filings(r, history, end, shares))
        for evidence in (
            history[:1],
            history + [("2020-09-01", "CCC", "d")],
            [(x, "BBB", "b") for x in ("2020-04-01", "2020-04-01")],
        ):
            self.assertIsNone(mt.switch_filings(r, evidence, end, shares))
        self.assertIsNone(mt.switch_filings(r, history, end, dict(a=90, b=111)))
        self.assertIsNone(mt.switch_filings(r, history, end, dict(a=90)))
        self.assertIsNone(mt.switch_filings(r, history, "2021-03-18", shares))

    def test_material_price_breaks_and_missing_days_block_completion(self):
        self.assertTrue(mt.comparable(np.array([20.0, 19.0, 20.0])))
        for x in ([], [100, 0, 100], [100, np.nan, 100], [100, 190, 180], [100, 50, 100]):
            self.assertFalse(mt.comparable(np.array(x)))

    def test_reconcile_estimates_without_reclassifying_original_outcomes(self):
        periods = json.loads((ROOT / "market-continuity.json").read_bytes())["periods"]
        for n, total in (("36", 75), ("60", 40)):
            study = periods[n]
            rows, dates = mt.dossiers(ROOT, n == "60")
            pending = {(r["day"], r["cik"]): r for r in rows if r["gain"] is None}
            observed = set()
            self.assertEqual(len(study["events"]), total)
            for x in study["events"]:
                key = (x["decision"], x["cik"])
                self.assertNotIn(key, observed)
                observed.add(key)
                r = pending[key]
                self.assertEqual(
                    (r["t"], r["acc"], r["gap"], r["union"]), (x["t"], x["acc"], x["gap"], x["union"])
                )
                epoch = dates[x["decision"]]
                self.assertEqual((x["entryDay"], x["end"]), (epoch["start"], epoch["end"]))
                self.assertAlmostEqual(x["gain"], 100 * (x["last"] / x["start"] - 1), places=4)
                if x["kind"] == "exchange":
                    self.assertAlmostEqual(x["last"], x["cash"] + x["ratio"] * x["newClose"], places=6)
                    self.assertLessEqual(abs(x["last"] / x["oldClose"] - 1), 0.05)
                else:
                    self.assertEqual(x["issuer"], x["cik"])
                    self.assertLessEqual(abs(x["shares"]), 15)
                r["alt"] = x["gain"]
            for r in rows:
                r.setdefault("alt", r["gain"])
            for k, get in (
                ("all", lambda x: True),
                ("union", lambda x: x["union"]),
                ("basket", lambda x: x["slot"]),
            ):
                selected = list(filter(get, rows))
                self.assertEqual(study["groups"][k]["base"], mt.summarize(selected, "gain"))
                self.assertEqual(study["groups"][k]["extended"], mt.summarize(selected, "alt"))
