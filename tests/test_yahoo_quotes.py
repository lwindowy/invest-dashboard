import datetime as dt
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pandas as pd
import requests
import yfinance as yf

import fetch_data as fetch
import screener
import sp500map
from yahoo_quotes import CompanyQuotes


class CompanyQuoteTests(unittest.TestCase):
    @patch("time.sleep")
    @patch("yahoo_quotes.yf.Ticker")
    def test_one_fetch_across_baskets_screener_company_and_map(self, ticker, sleep):
        today = dt.date(2026, 12, 20)
        quote = dict(symbol="A", currency="USD", marketCap=100, forwardPE=12, currentPrice=25)
        ticker.return_value = SimpleNamespace(info=quote)
        quotes = CompanyQuotes()
        config = {"fx_symbol": "FX", "watchlist": {"us": []},
                  "valuation": {"baskets": [{"name": "그룹", "id": "b", "tickers": ["A"]}]}}
        value = fetch.build_valuation(dict(yahoo={}, config=config, today=today, prev={}, quotes=quotes))
        self.assertEqual(value["baskets"]["b"]["value"], 12)
        ticker.assert_called_once_with("A")
        empty = pd.DataFrame(columns=[pd.Timestamp("2026-09-30")])
        ticker.return_value = SimpleNamespace(quarterly_income_stmt=empty, quarterly_balance_sheet=empty,
                                              quarterly_cashflow=empty)
        with patch.object(fetch.earnings, "build", return_value={}):
            fund = fetch.fundamentals("A", None, today, quotes)
            self.assertEqual(fund["forward_per"], 12)
        ticker.reset_mock()
        data = dict(v=screener.VERSION, universe=dict(tickers=["A"], fetched=str(today)))
        with patch.object(screener, "price_stats", return_value={}):
            screen = screener.build(config, data, today, self.fail, quotes=quotes)
            self.assertEqual(screen["rows"][0]["market_cap"], 100)
        uni = dict(rows=[dict(t="A", n="A", s="Tech", i="SW")])
        px = {"A": dict(price=30, asof=str(today), d1=1, w1=2, m1=3, ytd=4)}
        with patch.object(sp500map, "universe", return_value=uni), patch.object(sp500map, "prices", return_value=px), \
                patch.object(sp500map, "sec_shares", return_value={}):
            data = sp500map.build({}, {}, today, self.fail, quotes)
            self.assertEqual(data["rows"][0][4], 120)
        ticker.assert_not_called()
        sleep.assert_called_once()
        self.assertEqual(CompanyQuotes().cache, {})

    @patch("time.sleep")
    def test_refusal_is_terminal_for_new_requests_but_not_cached_quotes(self, _):
        for error in (requests.HTTPError(response=SimpleNamespace(status_code=403)),
                      requests.HTTPError(response=SimpleNamespace(status_code=429)),
                      yf.exceptions.YFRateLimitError()):
            quotes = CompanyQuotes()
            with patch("yahoo_quotes.yf.Ticker", side_effect=[SimpleNamespace(info={"x":1}), error]) as lookup:
                a = quotes.info("A")
                with self.assertRaises(type(error)):
                    quotes.info("B")
                self.assertIs(quotes.info("A"), a)
                with self.assertRaisesRegex(RuntimeError, "접근 제한"):
                    quotes.info("C")
                self.assertEqual(lookup.call_count, 2)

    @patch("time.sleep")
    @patch("yahoo_quotes.yf.Ticker")
    def test_stop_after_consecutive_failures_or_budget(self, ticker, _):
        quotes = CompanyQuotes()
        ticker.side_effect = [TimeoutError, TimeoutError, SimpleNamespace(info={"v":1}),
                              requests.ConnectionError, TimeoutError, requests.Timeout]
        for symbol in "ABCDEF":
            if symbol == "C":
                self.assertEqual(quotes.info(symbol), {"v":1})
            else:
                with self.assertRaises((TimeoutError, requests.ConnectionError, requests.Timeout)):
                    quotes.info(symbol)
        with self.assertRaisesRegex(RuntimeError, "3회"):
            quotes.info("G")
        self.assertEqual(ticker.call_count, 6)
        quotes = CompanyQuotes(seconds=1)
        with patch("yahoo_quotes.time.monotonic", side_effect=[0, 1.2]):
            quotes.info("A", ticker=SimpleNamespace(info={"v":1}))
        with self.assertRaisesRegex(RuntimeError, "시간"):
            quotes.info("B")

    @patch("time.sleep")
    def test_empty_and_wrong_issuer_are_not_cached(self, _):
        quotes = CompanyQuotes()
        for data in ({}, {"symbol":"B"}, None):
            with self.assertRaises(ValueError):
                quotes.info("A", ticker=SimpleNamespace(info=data))
        self.assertEqual(quotes.cache, {})
        quotes.info("A", ticker=SimpleNamespace(info={"symbol":"A"}))
        self.assertEqual(list(quotes.cache), ["A"])
