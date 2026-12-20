import datetime as dt
import unittest
from copy import deepcopy
from unittest.mock import patch

import review_prices as prices


DAY = dt.date(2026, 12, 20)
QUOTE_DATE = "2026-12-18"
STAMP = int(dt.datetime.fromisoformat(QUOTE_DATE + "T21:00:00+00:00").timestamp())


class Quotes:
    def __init__(self, failed=False):
        self.called = []
        self.failed = failed
        self.stopped = None
        self.cache = {}

    def info(self, symbol):
        self.called.append(symbol)
        if self.failed:
            raise TimeoutError()
        return dict(symbol=symbol, regularMarketPrice=10, regularMarketTime=STAMP, currency="USD",
                    financialCurrency="USD", forwardPE=20, priceToSalesTrailing12Months=2, marketCap=80,
                    freeCashflow=-4)


def bundle(n=5):
    rows = [dict(t=f"ABC{i}", cik=i+1, acc=f"filing{i}", end="2026-09-30", sales=200+i) for i in range(n)]
    companies = dict(fetched=str(DAY), rows=rows, quarter="2026Q3", sicQuarter="2026Q3",
                     sic={str(r["cik"]): "1234" for r in rows})
    data = dict(dailyReview={"queue": [dict(ticker=rows[0]["t"], acc=rows[0]["acc"])]})
    return data, companies


class ReviewPricesTest(unittest.TestCase):
    def test_screener_membership_untouched_and_quote_reuse(self):
        data, universe = bundle()
        client = Quotes()
        screen = {"rows": [dict(ticker="ABC1", price=10, fpe=12, asof=QUOTE_DATE)]}
        src = deepcopy([data, universe, screen])
        first = prices.build(data, universe, {}, screen, {}, DAY, client)
        self.assertEqual(client.called, ["ABC0", "ABC2", "ABC3", "ABC4"])
        self.assertEqual(first["targets"]["ABC0"]["group"], "SIC 1234")
        self.assertEqual(first["quotes"]["ABC0"]["fcf_yield"], -5)
        self.assertEqual(first["quotes"]["ABC1"]["source"], "스크리너")
        self.assertEqual(src, [data, universe, screen])
        second = prices.build(data, universe, {}, screen, {"reviewPrices": first}, DAY, client)
        self.assertEqual(first["quotes"], second["quotes"])
        self.assertEqual(second["requested"], 0)
        self.assertEqual(len(client.called), 4)

    def test_full_business_group_precedes_sic_and_no_double_count(self):
        targets = [t for group in prices.GROUPS for t in group["targets"]]
        self.assertEqual(len(targets), len(set(targets)))
        for g in prices.GROUPS:
            self.assertGreaterEqual(len(set(g["members"].values())), 4)
            for t in g["targets"]:
                self.assertIn(t, g["members"])
                self.assertNotIn(t, prices.comparison(t, g["members"], {}, {}, {})["peers"])
        ids = dict(prices.TARGETS["NVDA"]["members"], QCOM=1)
        found = prices.comparison("NVDA", ids, {}, {}, {})
        self.assertNotIn("QCOM", found["peers"])
        self.assertIn("AMD", found["peers"])
        ids = dict(ABC=1, ABCB=1, DEF=2, DEFA=2)
        self.assertEqual(prices.comparison("ABC", ids, {}, dict.fromkeys(ids, "Tools"), {})["peers"], ["DEF"])

    def test_missing_ambiguous_reused_or_expired_issuer(self):
        for field, value in (("ticker", "OTHER"), ("acc", "wrong"), ("end", "2026-09-29"), ("cik", 10)):
            data, u = bundle()
            data["dailyReview"]["queue"][0][field] = value
            self.assertFalse(prices.samples(data, u, {}, DAY)[1])
        data, u = bundle()
        self.assertFalse(prices.samples(data, u, {}, DAY+dt.timedelta(days=8))[1])
        u["rows"].append({**u["rows"][0], "cik": 50})
        self.assertFalse(prices.samples(data, u, {}, DAY)[1])

    def test_bad_issuer_currency_time_or_price_ignored(self):
        info = Quotes().info("A")
        for field, value in (("symbol","B"), ("currency","KRW"), ("regularMarketTime",None),
                             ("regularMarketTime",STAMP+4*86400), ("regularMarketTime",STAMP-8*86400),
                             ("regularMarketPrice", 0), ("regularMarketPrice", float("inf"))):
            self.assertIsNone(prices.from_info("A", 1, dict(info, **{field:value}), DAY))
        q = prices.from_info("A", 1, dict(info, financialCurrency="EUR", forwardPE=float("nan")), DAY)
        self.assertNotIn("fcf_yield", q)
        self.assertNotIn("fpe", q)

    @patch("review_prices.BATCH", 2)
    def test_bounded_batches_prioritize_untried_symbols_and_skip_after_stop(self):
        data, u = bundle()
        client = Quotes(failed=True)
        prior = {}
        for _ in range(7):
            result = prices.build(data, u, {}, {}, prior, DAY, client)
            self.assertLessEqual(result["requested"], 2)
            prior = {"reviewPrices": result}
        self.assertEqual(len(client.called), 10)
        self.assertEqual(len(set(client.called[:5])), 5)
        self.assertEqual(client.called[0], "ABC0")
        client.stopped = "403"
        halted = prices.build(data, u, {}, {}, {}, DAY, client)
        self.assertEqual(halted["requested"], 0)
        self.assertFalse(any(halted["attempts"].values()))

    def test_map_per_security_close_and_stale_retention_without_imputation(self):
        data, u = bundle()
        first = prices.build(data, u, {}, {}, {}, DAY, Quotes())
        prev = {"reviewPrices": first}
        mapping = {"asof": QUOTE_DATE, "rows": [["ABC0", "Name", "", "", 500]],
                   "universe": {"rows": [{"t": "ABC0", "cik": 1}], "fetched": str(DAY)},
                   "closes": {"ABC0": dict(price=100, asof=QUOTE_DATE, cik=1)}}
        day = DAY + dt.timedelta(days=1)
        result = prices.build(data, u, mapping, {}, prev, day, Quotes(failed=True))
        self.assertEqual(result["quotes"]["ABC0"]["price"], 100)
        self.assertNotIn("fpe", result["quotes"]["ABC0"])
        self.assertTrue(result["quotes"]["ABC1"]["stale"])
        del mapping["closes"]
        result = prices.build(data, u, mapping, {}, {}, day, Quotes(failed=True))
        self.assertNotIn("ABC0", result["quotes"])
        self.assertEqual(result["targets"]["ABC0"]["market"]["cap"], 500)
