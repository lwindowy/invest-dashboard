import copy
import datetime as dt
import unittest

import market_evidence as evidence
import market_funding as funds
import market_screen as screen
import statement_scope as scope
from test_market_screen import DAY, group
from test_watch_sources import event


class LiquidityChecks(unittest.TestCase):
    def setUp(self):
        self.periods = [
            dict(end=d, interest_expense=10) for d in ["2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]
        ]
        self.q = self.periods[-1]
        self.q.update(cash=95, debt_current=45, debt_due_1y=35, short_investments=60)
        self.r = dict(family="business", end=self.q["end"], op=60, fcf=-50, ocf=-20, capex=30)

    def test_debt_overlap_negative_cash_and_optional_marketable_assets(self):
        z = funds.funding(self.r, self.periods)
        self.assertEqual(z["near"], 45)
        self.assertEqual(z["cover"], round(95 / 45, 5))
        self.assertEqual(z["base"], 0)
        self.assertEqual(z["stress"], -4)
        self.assertEqual(z["withInvestments"], 56)
        self.assertEqual(z["service"], 1.5)
        self.assertEqual(z["months"], 12)
        self.q.update(debt_due_1y=80)
        falling = funds.funding(self.r, self.periods)
        self.assertEqual(falling["base"], -35)
        self.assertIn("shortfall", evidence.attention(dict(funding=falling)))
        for market in ("finance", "reit"):
            self.assertFalse(funds.funding(dict(self.r, family=market), self.periods))

    def test_no_principal_assumption_if_data_missing(self):
        del self.q["debt_current"]
        del self.q["debt_due_1y"]
        self.assertNotIn("base", funds.funding(self.r, self.periods))
        self.q["debt_current"] = 0
        self.periods[1].pop("interest_expense")
        zero = funds.funding(self.r, self.periods)
        self.assertEqual(zero["base"], 45)
        self.assertNotIn("cover", zero)
        self.assertNotIn("service", zero)
        self.assertNotIn("base", funds.funding(dict(self.r, fcf=None), self.periods))
        self.assertFalse(funds.funding(dict(self.r, end="2025-12-31"), self.periods))

    def test_separate_hardware_is_added_once_and_never_inherited_by_a_new_report(self):
        doc = dict(
            date="2026-11-05",
            end="2026-09-30",
            acc=scope.Q1,
            form="10-Q",
            url=event(scope.IREN, scope.Q1)["url"],
        )
        data = dict(
            cik=scope.IREN,
            currency="USD",
            doc=doc,
            quarterly=[
                dict(end="2025-09-30", revenue=240e6, capex=180e6),
                dict(end="2026-09-30", revenue=228e6, ocf=529e6, capex=2131e6, fcf=-1602e6, debt=10041e6),
            ],
            annual=[],
        )
        today = dt.date(2026, 12, 20)
        snapshot = copy.deepcopy(data)
        for fresh in (data, funds.scoped(data, today)):
            checked = funds.scoped(fresh, today)
            self.assertEqual(checked["equipment"], 2693e6)
            q = checked["quarterly"][-1]
            self.assertEqual(q["fcf"], -4295e6)
            self.assertNotIn("debt", q)
        self.assertEqual(data, snapshot)
        for changed in (dict(data, doc=dict(doc, acc="different")), dict(data, currency="AUD")):
            pending = funds.scoped(changed, today)
            self.assertTrue(pending["equipmentPending"])
            self.assertNotIn("fcf", pending["quarterly"][-1])
            self.assertNotIn("capex", pending["quarterly"][-1])
        data["quarterly"][-1]["revenue"] = 200e6
        with self.assertRaisesRegex(ValueError, "consolidated"):
            funds.scoped(data, today)


class StatementComparisons(unittest.TestCase):
    def setUp(self):
        self.facts, self.quotes = group()
        self.r = self.facts["A"]
        self.r.update(acc="0000000001-26-000100")
        self.other = dict(
            t="A",
            cik=self.r["cik"],
            end=self.r["end"],
            acc=self.r["acc"],
            sales=self.r["quarter"] * 0.2,
            book=dict(ttm=dict(fcf=-9e6)),
        )

    def test_veto_is_applied_before_building_peers(self):
        base = copy.deepcopy(self.facts)
        clean = evidence.reconcile(self.facts, dict(rows=[self.other]))
        result = screen.run(clean, self.quotes, DAY)
        veto = result["A"]
        self.assertEqual(veto["reason"], "discrepancy")
        for k in ("pe", "rank", "slot", "score", "model"):
            self.assertNotIn(k, veto)
        without = screen.run({t: r for t, r in self.facts.items() if t != "A"}, self.quotes, DAY)
        self.assertEqual(without["B"].get("peer"), result["B"].get("peer"))
        self.assertEqual(self.facts, base)

    def test_identical_accession_and_source_required_to_clear_a_previous_hold(self):
        before = dict(rows=evidence.reconcile(self.facts, dict(rows=[self.other])))
        self.assertEqual(set(before["rows"]["A"]["discrepancy"]), {"quarter", "fcf"})
        for change in (dict(cik=111), dict(end="2024-10-01"), dict(acc="another")):
            wrong = dict(rows=[dict(self.other, **change)])
            self.assertNotIn("discrepancy", evidence.reconcile(self.facts, wrong)["A"])
            self.assertIn("discrepancy", evidence.reconcile(self.facts, wrong, before)["A"])
        partial = dict(self.other, sales=self.r["quarter"], book={})
        self.assertEqual(
            evidence.reconcile(self.facts, dict(rows=[partial]), before)["A"]["discrepancy"], {"fcf": -9e6}
        )
        full = dict(partial, book=dict(ttm={"fcf": self.r["fcf"]}))
        self.assertNotIn("discrepancy", evidence.reconcile(self.facts, dict(rows=[full]), before)["A"])
        self.r.update(acc="next")
        self.assertNotIn("discrepancy", evidence.reconcile(self.facts, {}, before)["A"])
