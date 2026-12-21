import copy
from unittest import TestCase

import profiles
import statement_scope as scope
import watch_case
import watch_numbers
from test_watch_sources import CIK, STAMP, TODAY, T, event


class Equipment(TestCase):
    def setUp(self):
        q = event(scope.IREN, scope.Q1)
        self.doc = dict(date="2026-11-05", end="2026-09-30", acc=scope.Q1, form="10-Q", url=q["url"], codes=[])
        self.raw = dict(
            currency="USD",
            cik=scope.IREN,
            doc=self.doc,
            checked=str(TODAY),
            quarterly=[
                dict(end="2025-09-30", revenue=240_000_000, capex=180_000_000, ocf=142_000_000),
                dict(
                    end="2026-09-30",
                    revenue=228_000_000,
                    capex=2_131_000_000,
                    ocf=529_000_000,
                    fcf=-1_602_000_000,
                    debt=10_041_000_000,
                ),
            ],
            annual=[dict(end="2026-06-30", revenue=707_007_000, capex=2_998_006_000, ocf=2_100_418_000)],
        )

    def result(self):
        item = dict(cik=scope.IREN, ticker="IREN", market="us", feed=dict(docs=[self.doc], backup=self.raw))
        return watch_numbers.financials(item, {}, {}, None, TODAY)

    def test_only_consolidated_sales_and_confirmed_hardware(self):
        before = copy.deepcopy(self.raw)
        p = self.result()
        self.assertEqual(p["kind"], "public")
        self.assertEqual(p["equipment"], 2_693_000_000)
        self.assertEqual(p["quarters"][-1]["fcf"], -4_295_000_000)
        self.assertEqual(p["quarters"][-1]["growth"], -5.0)
        self.assertNotIn("debt", p["quarters"][-1])
        self.assertEqual(p["years"][-1]["capex"], 4_333_087_000)
        self.assertEqual(before, self.raw)
        self.raw["quarterly"][-1]["capex"] = 4_824_000_000
        self.assertEqual(self.result()["quarters"][-1]["fcf"], -4_295_000_000)

    def test_unverified_component_not_used_and_next_filing_must_be_checked(self):
        self.raw["quarterly"][-1]["capex"] = 1
        p = self.result()
        self.assertTrue(p["equipmentPending"])
        self.assertNotIn("fcf", p["quarters"][-1])
        self.assertFalse(watch_numbers.equipment_basis(self.raw, STAMP.date().replace(month=10)))
        self.raw["quarterly"][-1]["revenue"] = 200_000_000
        self.assertEqual(self.result(), {})
        self.raw["quarterly"][-1]["revenue"] = 228_000_000
        self.doc["acc"] = "0001878848-26-000099"
        self.assertEqual(self.result(), {})


class Introductions(TestCase):
    def setUp(self):
        self.item = dict(ticker=T, cik=CIK, market="us", deadline="2026-12-22T08:00:00Z")
        day = "2026-11-17"
        self.profile = dict(
            ticker=T,
            updated=day,
            management=[dict(name="B", role="CEO", src=[1])],
            one_liner=dict(text="회사 개요", src=[1]),
            sources=[dict(url=event()["url"], date=day)],
        )
        self.change = dict(
            date="2026-12-18", codes=["5.02"], form="8-K", acc=event()["accession"], url=event()["url"]
        )

    def test_preserve_receipted_context_and_mark_a_later_filing_even_if_feed_drops(self):
        info, people = watch_case.identity(self.item, dict(profile=self.profile), [], TODAY)
        self.item["report"] = dict(identity=info, leadership=dict(people=people))
        after, former = watch_case.identity(self.item, {}, [dict(self.change, form="10-K")], TODAY)
        self.assertEqual(people, former)
        self.assertTrue(after["outdated"])
        self.assertTrue(after["retained"])
        team = watch_case.leadership(self.item, {}, {}, former, [self.change], TODAY)
        self.assertTrue(team["verifyPeople"])
        self.item["report"] = dict(identity=after, leadership=team)
        self.assertTrue(watch_case.identity(self.item, {}, [], TODAY)[0]["outdated"])
        self.assertTrue(watch_case.leadership(self.item, {}, {}, former, [], TODAY)["verifyPeople"])
        self.assertNotIn("business", watch_case.identity(dict(self.item, conflict=True), {}, [], TODAY)[0])
        self.assertNotIn("business", watch_case.identity(dict(self.item, cik=CIK + 1), {}, [], TODAY)[0])
        self.assertNotIn("business", watch_case.identity(self.item, {}, [], TODAY.replace(year=2028))[0])

    def test_review_includes_new_officer_change_and_excludes_future(self):
        self.item["feed"] = dict(docs=[self.change])
        data = dict(stocks={T: {}}, watchResearch=dict(items={T: self.item}), generated_at=STAMP.isoformat())

        def queue():
            return profiles.build_queue(data, dict(items={T: self.profile}), TODAY)["items"]

        first = queue()[0]
        self.assertEqual(first["mode"], "review")
        self.assertEqual(first["reports"][0]["form"], "8-K")
        self.profile["checked"] = "2026-12-19"
        self.assertFalse(queue())
        self.change["date"] = "2027-04-18"
        self.assertFalse(queue())
        self.profile["updated"] = self.profile["checked"] = "2025-10-16"
        self.assertEqual(queue()[0]["mode"], "review")

    def test_new_issuer_inside_24_hours_precedes_repeatedly_unavailable_profile(self):
        old = dict(deadline="2026-11-25T15:20:00-04:00")
        data = dict(
            stocks={"OLD": {}, T: {}},
            watchResearch=dict(items={"OLD": old, T: self.item}),
            generated_at=STAMP.isoformat(),
        )
        self.assertEqual(profiles.build_queue(data, {}, TODAY)["items"][0]["ticker"], T)
