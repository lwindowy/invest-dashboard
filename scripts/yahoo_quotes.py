"""Company summaries shared by valuation, stocks, screener and the map during one run."""
import time

import requests
import yfinance as yf


class CompanyQuotes:
    """Keep one info response per symbol and stop repeated failures of this endpoint."""

    def __init__(self, seconds=240):
        self.remaining = seconds
        self.failures = 0
        self.stopped = None
        self.cache = {}

    def info(self, symbol, delay=0.15, ticker=None):
        if symbol in self.cache:
            return self.cache[symbol]
        if self.remaining <= delay and not self.stopped:
            self.stopped = "종목 요약 요청 시간 소진"
        if self.stopped:
            raise RuntimeError(self.stopped)
        start = time.monotonic()
        try:
            item = (ticker if ticker is not None else yf.Ticker(symbol)).info
            if not isinstance(item, dict) or not item:
                raise ValueError("빈 종목 요약")
            if item.get("symbol") and item["symbol"] != symbol:
                raise ValueError("종목 요약 티커 불일치")
            self.failures = 0
            self.cache[symbol] = item
            return item
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if isinstance(exc, yf.exceptions.YFRateLimitError) or status in (403, 429):
                self.stopped = "Yahoo 종목 요약 접근 제한"
            elif isinstance(exc, (TimeoutError, requests.Timeout, requests.ConnectionError, ConnectionError)) or (
                    type(exc).__module__.startswith("curl_cffi.") and
                    type(exc).__name__ in {"Timeout", "ReadTimeout", "ConnectTimeout", "ConnectionError"}):
                self.failures += 1
                if self.failures >= 3:
                    self.stopped = "종목 요약 연결 실패 3회 연속"
            else:
                self.failures = 0
            raise
        finally:
            if not self.stopped:
                time.sleep(delay)
            self.remaining -= time.monotonic() - start
