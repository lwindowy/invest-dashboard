#!/usr/bin/env python3
"""GitHub 요청(이슈) 제목을 읽어 관심 종목을 추가하거나 삭제한다.

제목 형식:  "종목 추가: TSLA"  또는  "종목 삭제: TSLA"
본문(선택): "이름: 테슬라"  — 화면에 보일 한글 이름. 없으면 Yahoo의 회사명을 쓴다.
한국 종목은 숫자 6자리만 적어도 된다(코스피 .KS, 코스닥 .KQ 순서로 찾는다).

결과 안내문은 result.md, 커밋 메시지는 commit.txt 에 쓴다. 바뀐 것이 없으면 commit.txt 를 만들지 않는다.
종목을 넣었으면 그 티커를 added.txt 에 쓴다(갱신이 끝난 뒤 회사 소개를 바로 쓰게 하려고).
"""
import json
import datetime as dt
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config/dashboard.json"
MAX_STOCKS = 40   # Yahoo 차단을 피하려고 종목 수에 상한을 둔다


def finish(message, commit=None):
    (ROOT / "result.md").write_text(message + "\n", encoding="utf-8")
    if commit:
        (ROOT / "commit.txt").write_text(commit + "\n", encoding="utf-8")
    print(message)
    sys.exit(0)


def lookup(symbol):
    """Yahoo에 있는 종목이면 (티커, 회사명), 없으면 None."""
    import yfinance as yf
    candidates = [symbol + ".KS", symbol + ".KQ"] if re.fullmatch(r"\d{6}", symbol) else [symbol]
    for ticker in candidates:
        try:
            tk = yf.Ticker(ticker)
            if len(tk.history(period="5d")) == 0:
                continue
            try:
                info = tk.info or {}
            except Exception:
                info = {}
            return ticker, info.get("longName") or info.get("shortName") or ticker
        except Exception as exc:
            print(f"조회 실패 {ticker}: {exc}", file=sys.stderr)
    # A missing quote need not block a US company whose public issuer
    # directory and independently addressed filing list agree.
    if re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", symbol):
        import watch_sources
        try:
            deadline = time.monotonic()+12
            index = watch_sources.public_file("tickers.json", deadline)
            cik = watch_sources.identify(index, symbol)
            source = watch_sources.public_file(f"events/{cik}.json", deadline)
            docs = watch_sources.events(source, symbol, cik, dt.datetime.now(dt.timezone.utc).date())
            if any(x["form"] in watch_sources.REPORTS for x in docs):
                return symbol, str(index[symbol]["name"])[:100]
        except Exception as exc:
            print(f"보조 공시 확인 실패 {symbol}: {type(exc).__name__}", file=sys.stderr)
    return None


def main():
    title = os.environ.get("ISSUE_TITLE", "")
    body = os.environ.get("ISSUE_BODY", "") or ""
    m = re.fullmatch(r"\s*종목\s*(추가|삭제)\s*[:：]\s*([A-Za-z0-9.\-]{1,12})\s*", title)
    if not m:
        finish("요청 제목을 이해하지 못했습니다. `종목 추가: TSLA` 또는 `종목 삭제: TSLA` 형식으로 적어 주세요.")
    action, symbol = m.group(1), m.group(2).upper()
    name_match = re.search(r"^\s*이름\s*[:：]\s*(.+?)\s*$", body, re.M)
    name = re.sub(r"[\x00-\x1f<>\"'`\\]", "", name_match.group(1))[:30].strip() if name_match else ""

    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    watch = config["watchlist"]
    everything = [(market, e) for market, entries in watch.items() for e in entries]

    def same(entry):
        return entry["ticker"] == symbol or re.sub(r"\.K[SQ]$", "", entry["ticker"]) == symbol

    if action == "삭제":
        found = [(market, e) for market, e in everything if same(e)]
        if not found:
            finish(f"`{symbol}` 은(는) 관심 종목에 없습니다. 바뀐 것은 없습니다.")
        market, entry = found[0]
        watch[market].remove(entry)
        CONFIG.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        finish(f"**{entry['name']} ({entry['ticker']})** 을(를) 관심 종목에서 뺐습니다. 데이터 갱신과 배포가 성공하면 사이트에 반영됩니다.",
               f"관심 종목 삭제: {entry['ticker']}")

    if any(same(e) for _, e in everything):
        finish(f"`{symbol}` 은(는) 이미 관심 종목에 있습니다. 바뀐 것은 없습니다.")
    if len(everything) >= MAX_STOCKS:
        finish(f"관심 종목이 이미 {MAX_STOCKS}개입니다. 다른 종목을 삭제한 뒤 다시 요청해 주세요.")
    found = lookup(symbol)
    if not found:
        finish(f"`{symbol}` 을(를) 시세나 공시 자료에서 확인하지 못했습니다. 티커를 확인해 주세요. "
               "한국 종목은 숫자 6자리(예: 005930)로 적습니다.")
    ticker, long_name = found
    market = "kr" if re.search(r"\.K[SQ]$", ticker) else "us"
    entry = {"ticker": ticker, "name": name or long_name,
             "addedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    if market == "kr":  # 한국 종목은 티커로 뉴스가 검색되지 않아 영문 회사명으로 찾는다
        entry["news_q"] = long_name
    watch.setdefault(market, []).append(entry)
    CONFIG.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "added.txt").write_text(ticker + "\n", encoding="utf-8")
    finish(f"**{name or long_name} ({ticker})** 을(를) 관심 종목에 넣었습니다. 데이터 갱신과 배포가 성공하면 사이트에 반영됩니다. "
           "종목 화면에서 자동 분석 진행 상황을 확인할 수 있습니다. 첫 보고서 목표는 등록 후 24시간 이내이며 확인하지 못한 자료는 따로 표시합니다.",
           f"관심 종목 추가: {ticker}")


if __name__ == "__main__":
    main()
