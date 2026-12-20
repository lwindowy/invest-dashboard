import datetime as dt
import unittest

import capital_metrics as cm
import daily_review
import kr_peers


class CapitalTests(unittest.TestCase):
    def setUp(self):
        self.r = dict(t="A", cik=50, acc="id", tag="Revenues", end="2026-09-30", sales=10, base=8)
        self.gaap = {}
        for tag, value in ((cm.OCF, 20), (cm.CAPEX, 10), ("NetIncomeLoss", 40), ("Revenues", 200)):
            self.add(tag, value)
            self.add(tag, 80, start="2026-07-01")
            self.add(tag, 60, accn="new")

    def add(self, tag, val, **changes):
        row = dict(start="2026-01-01", end="2026-09-30", accn="id", val=val)
        self.gaap.setdefault(tag, {"units":{"USD":[]}})["units"]["USD"].append({**row, **changes})

    def test_match_period_and_source(self):
        facts = {"facts":{"us-gaap":self.gaap}, "cik":50}
        m = daily_review.metrics(self.r, facts)
        self.assertEqual(m["cash"], 20)
        self.assertEqual(m["flows"], dict(start="2026-01-01", end="2026-09-30",
                                          cash=20, capex=10, fcf=10, conversion=50, intensity=5))
        with self.assertRaises(ValueError):
            daily_review.metrics(self.r, {**facts, "cik":51})

    def test_missing_or_ambiguous_never_becomes_zero(self):
        self.add(cm.CAPEX, 11)
        self.gaap["NetIncomeLoss"]["units"]["USD"][0]["start"] = "2026-01-02"
        metrics = cm.year_to_date(self.r, self.gaap)
        self.assertEqual(metrics["cash"], 20)
        self.assertTrue(all(metrics[k] is None for k in ("fcf", "capex", "conversion", "intensity")))
        self.add(cm.OCF, 21)
        self.assertIsNone(cm.year_to_date(self.r, self.gaap)["cash"])
        self.assertEqual(cm.year_to_date(self.r, {}), {})

    def test_zero_and_negative_values(self):
        self.assertEqual(cm.cash_metrics(-10, 0, 25, 30),
                         dict(cash=-10, capex=0, fcf=-10, conversion=-40, intensity=0))
        self.assertEqual(cm.cash_metrics(0, -2, -2, 0),
                         dict(cash=0, capex=None, fcf=None, conversion=None, intensity=None))

    def test_ttm_requires_same_issuer_usd_and_quarter(self):
        c = dict(cik=50, currency="USD", ttm=dict(end=self.r["end"], ocf=20, capex=1, revenue=10))
        self.assertEqual(cm.trailing(self.r, c)["intensity"], 10)
        for override in (dict(cik=51), dict(currency="EUR"), dict(stale=True), dict(ttm={"end":"2026-06-30"})):
            self.assertIsNone(cm.trailing(self.r, dict(c, **override)))

    def test_keep_review_only_while_queued(self):
        row = dict(acc="id", ticker="A", status="정성 검토", annual=dict(filed="2026-02-19", unused=True))
        prior = dict(bySector={"산업":dict(date="2026-12-01", results=[row])})
        state = dict(queue=[row], conditional=[], bySector={})
        daily_review.retain_notes(state, prior)
        self.assertEqual(state["notes"]["id"]["annual"], {"filed":"2026-02-19"})
        new = dict(state, queue=[])
        daily_review.retain_notes(new, state)
        self.assertEqual(new["notes"], {})
        current = dict(state, bySector=prior["bySector"])
        daily_review.retain_notes(current, state)
        self.assertEqual(current["notes"], {})


class KoreanPeriods(unittest.TestCase):
    def test_comparison_days_start_at_month_end(self):
        def get(code):
            periods = ("202509", "202609")
            return dict(financeInfo=dict(itemCode=code,
                trTitleList=[dict(key=d, isConsensus="N") for d in periods],
                rowList=[dict(title=k, columns={d:dict(value="10") for d in periods}) for k in ("매출액", "영업이익")]))
        for age, n in ((27,0), (28,2), (180,2), (181,0)):
            day = dt.date(2026, 9, 30) + dt.timedelta(days=age)
            self.assertEqual(len(kr_peers.compare(0, day, get)["items"]), n)
