import datetime as dt
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import company_research as research
import emerging
import industry_history
import industry_scan
import trailing_value

DAY = dt.date(2026, 12, 20)
BASE = Path(__file__).resolve().parents[1]
ACC = "0000000001-26-000001"


def row(**kw):
    unit = 1_000_000
    return dict(dict(acc=ACC, cik=1, t="X", end="2026-09-30", base=100*unit, sales=120*unit,
                     growth=20, prior=13, op=15*unit, old=9*unit, tag="Revenues"), **kw)


class Inflections(unittest.TestCase):
    def test_business_improvement_can_precede_gaap_profit(self):
        self.assertEqual(emerging.signal(row()), "leverage")
        self.assertEqual(emerging.signal(row(old=-1, op=2_000_000, sales=110_000_000, growth=10)), None)
        self.assertEqual(emerging.signal(row(old=0, op=3_300_000, sales=110_000_000, growth=10)), "turn")
        early = row(sales=115_000_000, old=-12_000_000, op=-8_000_000, growth=15)
        self.assertEqual(emerging.signal(early), "narrow")
        self.assertFalse(industry_scan.growth(early))
        # Reported loss in dollars must narrow as well as percentage of total sales.
        self.assertIsNone(emerging.signal(row(old=-11_000_000, op=-12_000_000, sales=250_000_000)))
        self.assertIsNone(emerging.signal(row(old=-60_000_000, op=-45_000_000)))
        self.assertEqual(emerging.signal(row(old=10_000_000, op=12_500_000, sales=125_000_000)), "scale")
        self.assertIsNone(emerging.signal(row(old=10_000_000, op=12_500_000, sales=125_000_000, prior=None)))

    def test_rule_priority_rounding_and_ambiguous_sales(self):
        self.assertEqual(emerging.signal(row(old=-1, sales=140_000_000)), "turn")
        self.assertEqual(emerging.signal(row(sales=110_000_000, prior=5)), "leverage")
        self.assertIsNone(emerging.signal(row(sales=110_000_000, prior=5.01)))
        for change in ({"tag": "partial"}, {"tag": "combined"}, {"scopeConflict": True},
                       {"base": 9_999_999}, {"op": None}, {"old": False}, {"sales": float("nan")}):
            self.assertIsNone(emerging.signal(row(**change)))
        self.assertIsNone(industry_scan.quarterly_comparison("X", {"X": row(scopeConflict=True)},
                                                             {"peers": []}, {"X": 1}, "2026-12-18"))

    def test_eight_checks_are_vetoes_and_missing_is_not_a_failure(self):
        inputs = dict(liquidity=1.2, liabilitiesPct=80, perShare=10, dilution=10, cash=100, fcf=1, sbcPct=15)
        self.assertEqual(len(emerging.strength(row(prior=10), inputs)["clear"]), 8)
        result = emerging.strength(row(prior=None), dict(inputs, fcf=0, cash=False, perShare=9.99))
        self.assertEqual([len(result[k]) for k in ("clear", "fail", "missing")], [4, 2, 2])
        self.assertEqual(len(emerging.strength(row(prior=None), {})["missing"]), 8)

    def test_mix_is_filed_revenue_only_and_requires_a_current_match(self):
        source = {"date": "2026-11-01", "url": "https://www.sec.gov/Archives/edgar/data/1/abc"}
        seg = {"label": "분기 매출 구성", "unit": "백만 달러",
               "series": [{"name": "a", "key": "a"}, {"name": "b", "key": "b"}],
               "rows": [dict(q="25.09", a=20, b=80, src=[1]), dict(q="26.09", a=60, b=60, src=[1])]}
        t = dict(sources=[source], segments=seg)
        self.assertEqual(research.mix(row(), t, DAY)["end"], 50)
        for k, v in (("label", "고객 매출 비중"), ("unit", "%")):
            self.assertIsNone(research.mix(row(), dict(t, segments=dict(seg, **{k: v})), DAY))
        self.assertIsNone(research.mix(row(cik=2), t, DAY))
        self.assertIsNone(research.mix(row(sales=100e6), t, DAY))
        self.assertIsNone(research.mix(row(), t, dt.date(2026, 10, 1)))
        seg["rows"][1]["a"] = 46
        seg["rows"][1]["b"] = 74
        self.assertIsNone(research.mix(row(), t, DAY))

    def test_separate_operating_and_priced_peers(self):
        rows = {t: row(t=t, cik=i+1) for i, t in enumerate("XABCD")}
        rows["D"].update(end="2026-06-30")
        self.assertEqual(research.peers(rows["X"], {"peers": list("ABCD")}, rows)["tickers"], list("ABC"))
        rows["C"]["scopeConflict"] = True
        self.assertEqual(research.peers(rows["X"], {"peers": list("ABCD")}, rows), {})
        group = dict(peers=list("ABCD"), group="stated", basis="사업 분야")
        pool = {t: dict(ticker=t, asof="2026-12-18", ps=2+i, fcf_yield=-2+i, fpe=-1 if i==3 else 12)
                for i, t in enumerate("XABCD")}
        pool["D"]["asof"] = "2026-12-17"
        result = industry_scan.valuation("X", group, pool)
        self.assertNotIn("cheap", result)
        self.assertEqual(result["salesBasis"], {"count": 3, "median": 4, "gap": 50})
        self.assertEqual(result["cashBasis"], {"count": 3, "median": 0, "gap": -2})
        self.assertEqual(result["peers"], ["A", "B"])

    def test_price_check_does_not_classify_absent_peer_yields_as_unfavorable(self):
        cash = {"margin": 0, "cashYield": 3, "ownerYield": 0.3}
        comparison = {"ps": {"gap":20}}
        checks = trailing_value.price_checks(cash, comparison)
        self.assertEqual([len(checks[k]) for k in ("clear", "fail", "missing")], [3,1,1])
        self.assertIsNone(trailing_value.value_clue("scale", 8, cash, comparison))
        self.assertEqual(trailing_value.value_clue("scale", 8, dict(cash,margin=0.1),
                                                  dict(comparison,cashYield={"gap":0})), "small")

    def test_relative_cash_and_sales_require_identical_dates_and_leave_one_out(self):
        def item(i, ps, cy):
            return dict(cik=i, end="2026-09-30", book={"ttm": dict(asof="2026-12-18", ps=ps, cashYield=cy,
                                                                   ownerYield=cy-1, margin=10)})
        rows = {t: item(i, v, 3) for i, (t, v) in enumerate(zip("ABCD", [2, 4, 6, 10]))}
        x = item(5, 4, 4)
        ttm = x["book"]["ttm"]
        def check(n=8):
            ref = trailing_value.relative(x, list(rows), rows)
            return trailing_value.value_clue("scale", n, ttm, ref)
        self.assertEqual(check(), "sensitive")
        rows["D"]["book"]["ttm"]["margin"] = -1
        group = trailing_value.relative(x, [*rows, "ALT"], dict(rows, ALT=rows["B"]))
        self.assertEqual(group["peers"], list(rows))
        self.assertEqual(group["profitable"]["peers"], ["A", "B", "C"])
        self.assertEqual(group["profitable"]["ps"]["median"], 4)
        rows["A"]["book"]["ttm"]["cashYield"] = 0
        self.assertNotIn("ps", trailing_value.relative(x, list(rows), rows)["profitable"])
        rows["A"]["book"]["ttm"]["cashYield"] = 3
        ttm["ps"] = 2
        self.assertEqual(check(), "stable")
        self.assertIsNone(check(7))
        rows["D"]["book"]["ttm"]["asof"] = "2026-12-19"
        self.assertEqual(check(), "small")
        ttm["ownerYield"] = 0
        self.assertIsNone(check())
        ttm["ownerYield"] = 1
        rows["A"]["end"] = "2026-08-29"
        self.assertIsNone(check())
        rows["A"]["end"] = "2026-09-29"
        rows["A"]["scopeConflict"] = True
        self.assertIsNone(check())


class Evidence(unittest.TestCase):
    def test_recent_sales_with_three_year_margins_use_totals_and_keep_losses(self):
        years = [dict(end=f"{2023+i}-12-31", revenue=rev, fcf=flow, net_income=net)
                 for i, (rev, flow, net) in enumerate([(100, -10, -20), (100, 10, 40), (300, 50, 30)])]

        def calc(rows, cap=1000):
            return research.margin_sensitivity(rows, {"revenue": 200}, cap, "2026-09-30")

        self.assertEqual(calc(years), dict(netMargin=10, fcfMargin=10, pe=50, cashYield=2))
        self.assertFalse(calc(years[:2]))
        self.assertFalse(calc(years, cap=0))
        for changes in (dict(end="2026-12-31"), dict(revenue=0), dict(fcf=None), dict(net_income=float("nan"))):
            self.assertFalse(calc([*years[:2],dict(years[2], **changes)]))
        loss = calc([*years[:2], dict(years[2], fcf=-50, net_income=-40)])
        self.assertIsNone(loss["pe"])
        self.assertEqual(loss["cashYield"], -2)

    def test_issuer_research_notes_do_not_become_guidance_or_cross_filings(self):
        for code, item in research.OPERATIONS.items():
            if item.get("kind") != "statement":
                continue
            cik = int(code)
            row = dict(item, cik=cik, tag=research.DRIVERS[cik]["tag"])
            evidence = research.operating_evidence(row, {}, DAY)
            self.assertNotIn("goal", evidence)
            self.assertEqual(evidence["acc"], item["acc"])
            for change in (dict(acc=ACC), dict(op=-100), dict(scopeConflict=True), dict(end="2026-12-31"),
                           dict(base=0), dict(tag="partial")):
                self.assertFalse(research.operating_evidence(dict(row, **change), {}, DAY))
            self.assertFalse(research.operating_evidence(row, {}, dt.date(2026, 10, 1)))

    def test_trends_and_ttm_reject_period_gaps_and_future_versions(self):
        q = []
        for year in (2025, 2026):
            for m, end in [(1, "03-31"), (4, "06-30"), (7, "09-30"), (10, "12-31")]:
                if year == 2026 and m==10:
                    continue
                q.append(dict(start=f"{year}-{m:02}-01", end=f"{year}-{end}",
                              revenue=100e6 if year==2025 else 120e6, op_income=15e6,
                              net_income=10, ocf=10, capex=6, sbc=1, current_assets=18, current_liabilities=10))
        co = {"quarterly": q, "annual": [{"end":"2025-12-31"}],
              "shares_basic_q": [dict(end=r["end"], shares=100 if r["end"] < "2026" else 125) for r in q]}
        x = research.operating(co, row(), DAY)
        self.assertEqual(x["streak"], 3)
        self.assertEqual(x["current"]["perShare"], -4)
        self.assertEqual(x["current"]["liquidity"], 1.8)
        self.assertEqual(x["ttm"]["afterSbc"], 12)
        self.assertEqual(x["ytd"]["fcf"], 12)
        self.assertEqual(x["ytd"]["conversion"], 100)
        bad = deepcopy(co)
        bad["quarterly"][-2]["start"] = "2026-04-02"
        v = research.operating(bad, row(), DAY)
        self.assertNotIn("ttm", v)
        self.assertNotIn("ytd", v)
        self.assertEqual(v["streak"], 2)
        q[-1]["op_income"] = 14e6
        self.assertEqual(research.operating(co, row(), DAY), {})

    def test_independent_frames_are_compared_against_the_source_rows(self):
        v = dict(accn=ACC, filed="2026-11-01", form="10-Q", start="2026-07-01", end="2026-09-30")
        def gaap(rev):
            return {"Revenues": {"units": {"USD": rev}},
                    "OperatingIncomeLoss": {"units":{"USD":[dict(v,val=15e6)]}}}
        x = dict(v,val=120e6)
        self.assertEqual(len(research.quarters_from_facts(gaap([x, x]), row(), DAY)), 1)
        for bad in (dict(x, accn="not-this-report"), dict(x, filed="2027-01-01"), dict(x, start="2026-01-01"),
                    dict(x, val=120), dict(x,val=True)):
            self.assertEqual(research.quarters_from_facts(gaap([bad]), row(), DAY), [])
        self.assertEqual(research.quarters_from_facts(gaap([x,dict(x,val=110e6)]), row(), DAY), [])

    def test_ambiguous_pay_amended_pay_and_two_kinds_of_value(self):
        def data(values):
            docs = [dict(start="2025-01-01", end="2025-12-31", accn=ACC, form="DEF 14A",
                         filed="2026-04-01", val=v) for v in values]
            return {"units":{"USD":docs}}
        facts = {"ecd":{"PeoTotalCompAmt": data([12]), "PeoActuallyPaidCompAmt": data([-122])}}
        pay = research.compensation(facts, DAY)
        self.assertEqual(pay["adjusted"],-122)
        self.assertEqual(pay["total"],12)
        self.assertIsNone(research.compensation(facts,dt.date(2026,3,31)))
        self.assertEqual(research.governance({},row(),{},{"pay":pay},DAY)["pay"],pay)
        newer = {"proxy":{"date":"2026-06-01"}}
        self.assertNotIn("pay",research.governance({},row(),newer,{"pay":pay},DAY))
        facts["ecd"]["PeoTotalCompAmt"] = data([12,14])
        self.assertIsNone(research.compensation(facts,DAY))

    def test_plan_flags_owners_transaction_dates_and_filing_dates(self):
        x = dict(code="P", owner="Exec", date="2026-11-11", filed="2026-11-12", value=500, acc=ACC)
        co = dict(cik=1, insider=[x, x, dict(x,code="S",planned=True), dict(x,owner="Other",code="S"),
                                 dict(x, code="F"), dict(x, date="2025-01-01"), dict(x, filed="2026-12-20")])
        d = dict(sec=dict(companies={"X":co},fetched="2026-12-19"))
        data = research.governance(d,row(),{}, {},DAY)["insiders"]
        self.assertEqual(len(data["trades"]),3)
        for key in ("plannedSales","otherSales","buys"):
            self.assertEqual(data[key],dict(count=1,persons=1,value=500))
        self.assertNotIn("insiders", research.governance(d,row(cik=3),{}, {},DAY))

    def test_issuer_and_period_specific_public_guidance(self):
        entry=research.OPERATIONS["1321655"]
        r = row(cik=1321655, sales=entry['sales'])
        self.assertEqual(research.operating_evidence(r,{},DAY)["state"],"결과 대기")
        self.assertEqual(research.operating_evidence(dict(r,sales=1),{},DAY),{})
        today=dt.date(2027,2,15)
        following=dict(r,end="2026-12-31")
        quarter=dict(start="2026-10-01",end="2026-12-31",revenue=entry["goal"]["low"])
        self.assertEqual(research.operating_evidence(following,{"quarterly":[quarter]},today)["state"],"범위 안")
        for n, state in [(1,"범위 미달"),(entry["goal"]["high"]+1,"상단 초과")]:
            co={"quarterly":[dict(quarter,revenue=n)]}
            self.assertEqual(research.operating_evidence(following,co,today)["state"],state)
        co={"quarterly":[dict(quarter,start="2026-01-01")]}
        self.assertEqual(research.operating_evidence(following,co,today)["state"],"결과 미확인")
        # Operating ARR is not an accounting revenue line.
        p=research.operating_evidence(dict(following,cik=1878848),{"quarterly":[quarter]},dt.date(2027,3,31))
        self.assertNotIn("bridge",p)
        self.assertNotIn("result",p)

    def test_reference_expires_and_filing_edits_prevent_reuse(self):
        x=research.ARCHIVE[914475]
        r=row(t="NBIX", cik=x["cik"], acc=x["acc"], tag=x["tag"], end=x["end"], sales=x["now"]["revenue"],
              base=x["old"]["revenue"], op=x["now"]["op_income"], old=x["old"]["op_income"])
        b=research.archived(r,DAY)
        self.assertEqual(len(b["years"]),3)
        self.assertEqual(b["streak"],8)
        self.assertEqual(b["ttm"]["fcf"],1_039_700_000)
        self.assertEqual(b["ttm"]["afterSbc"],804_600_000)
        self.assertEqual(b["current"]["dilution"],2.213)
        for k, v in (("scopeConflict",True),("op",0),("base",1),("tag","other"),("acc",ACC),("cik",1)):
            self.assertEqual(research.archived(dict(r,**{k:v}),DAY),{})
        self.assertEqual(research.archived(r,dt.date(2027,6,1)),{})
        self.assertEqual(research.archived(r,dt.date(2026,10,1)),{})
        quote=research.reference_quote(r,{},DAY)
        self.assertEqual(quote["price"],161.34)
        self.assertEqual(research.reference_quote(r,{},DAY+dt.timedelta(days=7)),{})
        real=dict(price=161,asof="2026-12-18")
        self.assertIs(research.reference_quote(r,real,DAY),real)
        real.update(asof="2026-12-19",price=161.34)
        self.assertIs(research.reference_quote(r,real,DAY),real)
        self.assertEqual(research.reference_quote(dict(r,t="X"),{},DAY),{})

    def test_mixed_business_uses_operating_peers_and_explains_the_shortfall(self):
        info = dict(industry="금융·부동산", value=dict(group="AI 클라우드 인프라", possible=2),
                    management={}, financial={})
        status, risks, _ = industry_scan.evaluate(info, {}, DAY)
        self.assertEqual(status, "special")
        self.assertIn("AI 클라우드 비교사가 2곳", risks[0])
        self.assertNotIn("자본 규제", risks[0])
        self.assertIn("자본 규제", industry_scan.evaluate(dict(info, value={}), {}, DAY)[1][0])

    def test_first_unpriced_signal_and_subsequent_matching_report(self):
        r = row()
        item=dict(r,financial={"opMargin":10},value={},growthPass=False,signal="turn")
        scan=dict(fresh=True,day=str(DAY),rows=[item])
        log=industry_history.observe({},scan,{"X":r}, DAY)
        self.assertFalse(log["samples"])
        key="1/2026-09-30"
        archived = dict(item, signal="mix", book={"mix":{"archived":True}})
        self.assertFalse(industry_history.observe({},dict(scan,rows=[archived]),{"X":r},DAY)["signals"])
        self.assertEqual(log["signals"][key]["signal"],"turn")
        item["signal"]="scale"
        self.assertEqual(industry_history.observe(log,scan,{"X":r},DAY),log)
        day=DAY.replace(year=2027)
        later=dict(scan,day=str(day),rows=[])
        after=row(t="RENAMED",end="2027-09-30",acc="0000000001-27-000052",op=40e6)
        for invalid in [dict(after,tag="old"),dict(after,end="2027-06-30"),dict(after,scopeConflict=True),
                        dict(after,cik=3),dict(after,op=None)]:
            self.assertEqual(industry_history.observe(log,later,{"X":invalid},day)["signalReviews"],{})
        self.assertIs(industry_history.observe(log,dict(later,fresh=False),{"X":after},day),log)
        updated=industry_history.observe(log,later,{"RENAMED":after},day)
        self.assertEqual(updated["signalReviews"][key]["op"],40e6)
        self.assertFalse(log["signalReviews"])
