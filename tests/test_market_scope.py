import datetime as dt
import unittest

import market_scope as cap


class CapitalSpend(unittest.TestCase):
    def setUp(self):
        self.tag = cap.PRODUCTIVE
        self.a = dict(
            cik=2,
            fp="FY",
            submitted=dt.date(2021, 2, 20),
            ending=dt.date(2020, 12, 31),
            adsh="A",
            amounts={0: {self.tag: 110}},
        )
        self.q = dict(
            cik=2,
            fp="Q3",
            submitted=dt.date(2021, 11, 3),
            ending=dt.date(2021, 9, 30),
            adsh="Q",
            amounts={0: {self.tag: 90}, 1: {self.tag: 72}},
        )

    def test_reporting_window_and_original_accessions(self):
        result = dict(cap.totals([self.a, self.q]))
        self.assertEqual(result["A"], dict(basis=self.tag, prior=None, capex=110))
        self.assertEqual(result["Q"], dict(basis=self.tag, prior="A", capex=128))
        self.assertIsNone(cap.reported(self.q, None))
        for wrong in (dict(cik=3), dict(ending=dt.date(2021, 3, 1)), dict(submitted=self.q["submitted"])):
            self.assertIsNone(cap.reported(self.q, dict(self.a, **wrong)))

    def test_refuse_to_merge_partial_tags_or_conflicting_periods(self):
        for old in (
            {cap.PPE: 110},
            {cap.PPE: None, self.tag: 110},
            {self.tag: 110, cap.ALTERNATIVE[1]: 110},
            {self.tag: 71},
            {self.tag: None},
            {self.tag: -110},
            {self.tag: float("inf")},
            {},
        ):
            self.assertIsNone(cap.reported(self.q, dict(self.a, amounts={0: old})))
        self.assertIsNone(cap.reported(dict(self.a, amounts={0: {"Other": 110}}), None))
        direct = dict(self.a, amounts={0: {cap.PPE: 80, self.tag: 110}})
        self.assertEqual(cap.reported(direct, None)["capex"], 80)
        self.assertIsNone(cap.reported(dict(self.q, amounts={0: {self.tag: 90}}), self.a))

    def test_missing_cash_or_known_spend_cannot_change(self):
        item = dict(family="business", ocf=500)
        proof = cap.reported(self.a, None)
        for change in (
            dict(ocf=None),
            dict(family="finance"),
            dict(family="reit"),
            dict(wait="filing"),
            dict(capex=0),
            dict(fcf=0),
            dict(quarters=3),
        ):
            self.assertIsNone(cap.adjust(dict(item, **change), proof, None))
        self.assertIsNone(cap.adjust(item, None, None))
