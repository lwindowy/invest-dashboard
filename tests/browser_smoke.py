"""Test a complete Pages snapshot in isolated Chromium contexts without external requests.

python tests/browser_smoke.py --data site/data [--chromium /usr/bin/chromium]
"""
import argparse
import datetime as dt
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parents[1] / "site"
ORIGIN = "http://127.0.0.1:8765"
INVALID = re.compile(r"\b(NaN|Infinity|Invalid Date|undefined)\b")


class Snapshot:
    def __init__(self, browser, folder, width):
        self.folder = folder.resolve()
        self.data = json.loads((folder / "dashboard.json").read_text(encoding="utf-8"))
        self.failed, self.override, self.count, self.errors = set(), {}, Counter(), []
        self.page = page = browser.new_page(viewport={"width": width, "height": 940},
                                           locale="ko-KR", timezone_id="Asia/Seoul")
        page.set_default_timeout(10000)
        page.clock.set_fixed_time(dt.datetime.fromisoformat(self.data["generated_at"]))
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.context.route("**/*", self.respond)
        page.add_init_script("""if (window === top) {
          window.open = url => { window.issue = url; };
          const interval = window.setInterval;
          window.setInterval = (fn,ms,...args) => {
            if (ms === 600000) { window.refresh = fn; return 1; }
            return interval(fn,ms,...args);
          };
        }""")

    def respond(self, route):
        url = urlsplit(route.request.url)
        if url.netloc != "127.0.0.1:8765" or route.request.method != "GET":
            return route.abort()
        name = unquote(url.path).lstrip("/") or "index.html"
        if name.startswith("data/"):
            key = name[5:].removesuffix(".json")
            self.count[key] += 1
            if key in self.failed:
                return route.fulfill(status=503)
            if key in self.override:
                return route.fulfill(json=self.override[key])
            root, name = self.folder, key + ".json"
        else:
            root = SITE
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return route.fulfill(status=404)
        return route.fulfill(path=path)

    def visit(self, tab, selector):
        self.page.goto(f"{ORIGIN}/#{tab}")
        self.page.locator(selector).first.wait_for()
        self.check()

    def check(self):
        assert not self.errors, self.errors
        page = self.page
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url
        assert not INVALID.search(page.locator("#view").inner_text()), page.url
        for modal in page.locator("dialog[open]").all():
            assert not INVALID.search(modal.inner_text()), page.url
            assert modal.evaluate("d=>d.getBoundingClientRect().width <= innerWidth"), page.url

    def stocks(self):
        p, loc = self.page, self.page.locator
        self.visit("stocks/%", "[data-add]")
        loc("[name=ticker]").fill("brk-b")
        loc("[name=name]").fill("예시 & A")
        loc("[data-add] button").click()
        url = urlsplit(p.evaluate("window.issue"))
        assert url.hostname == "github.com" and url.path == "/" + self.data["site"]["repo"] + "/issues/new"
        params = parse_qs(url.query)
        assert params["title"] == ["종목 추가: BRK-B"] and "이름: 예시 & A" in params["body"][0]
        when = dt.datetime.fromisoformat(self.data["generated_at"]) + dt.timedelta(minutes=30)
        self.override["dashboard"] = {**self.data, "generated_at": when.isoformat()}
        p.evaluate("window.refresh()")
        loc("#apply-update").wait_for()
        assert loc("[name=ticker]").input_value() == "brk-b"
        del self.override["dashboard"]
        p.reload()
        loc("[data-act=edit]").click()
        watch = self.data["watchlist"]["us"]
        first, second = (entry["ticker"] for entry in watch[:2])
        loc(f'[data-act=up][data-t="{second}"]').click()
        assert loc("[data-act=fav]").first.get_attribute("data-t") == second
        loc(f'[data-act=fav][data-t="{first}"]').click()
        assert loc(f'[data-act=down][data-t="{first}"]').is_disabled()
        loc(f'[data-act=hide][data-t="{second}"]').click()
        loc("[data-act=edit]").click()
        p.reload()
        loc("[data-add]").wait_for()
        assert not loc(f'.stock-name a[href="#stocks/{second}"]').count()
        self.check()
        for ticker in self.data["stocks"]:
            self.visit("stocks/" + ticker, f'#fin[data-t="{ticker}"]')
            loc("#calc p").first.wait_for()
            assert not loc("[data-retry-stock]").count(), ticker
            self.check()

    def dialogs(self, ticker):
        p, loc = self.page, self.page.locator
        self.visit("stocks/" + ticker, f'#fin[data-t="{ticker}"]')
        loc("#calcout").wait_for()
        loc("[data-calc=years]").fill("0")
        assert "년 뒤 예상 주가" not in loc("#calcout").inner_text()
        loc("[data-calc-reset]").click()
        for key in ("research", "business", "payoff", "hyp"):
            loc(f'[data-{key}="{ticker}"]').first.click()
            modal = loc("dialog[open]")
            modal.wait_for()
            if key == "payoff":
                modal.locator("[data-example]").click()
                modal.locator("[data-odd]").first.fill("0")
                assert modal.locator("[data-save]").is_disabled()
                modal.locator("[data-odd]").first.fill("25")
                modal.locator("[data-save]").click()
                assert "저장했습니다" in modal.locator("[data-msg]").inner_text()
            if key == "hyp":
                modal.locator("button[type=submit]:enabled").wait_for()
                modal.locator("[name=idea]").fill("로컬 검증용 가설")
                modal.locator("button[type=submit]").click()
                assert "저장했습니다" in modal.locator("[role=status]").inner_text()
            self.check()
            p.keyboard.press("Escape")
            modal.wait_for(state="hidden")
        self.visit("journal", "#journal-items")
        assert "로컬 검증용 가설" in loc("#journal-items").inner_text()
        self.visit("opportunities", "#pick45")
        loc("#pick45").select_option(ticker)
        loc("[data-scenario45='']").click()
        loc("[data-record45]:enabled").click()
        assert "저장했습니다" in loc(".sc-msg").inner_text()
        self.check()
        p.keyboard.press("Escape")

    def markets(self):
        p, loc = self.page, self.page.locator
        self.visit("home", "#week-hyp")
        loc("#btn-settings").click()
        loc("#btn-color").click()
        loc("#density").select_option("compact")
        loc("#display-settings [data-sync-open]").click()
        loc("#sync-dialog[open] #sync-details").wait_for()
        self.check()
        p.keyboard.press("Escape")
        loc("#display-settings [data-ui-close]").click()
        loc("#btn-theme").click()
        style = loc("html").evaluate("e=>[e.dataset.color,e.dataset.theme]")
        p.reload()
        loc("#week-hyp").wait_for()
        assert style == ["us", "dark"]
        assert loc("html").evaluate("e=>[e.dataset.color,e.dataset.theme]") == style
        assert loc("html").get_attribute("data-density") == "compact"
        self.visit("home/market", "[data-help]")
        loc("[data-help]").first.click()
        loc("#help-dialog[open]").wait_for()
        self.check()
        p.keyboard.press("Escape")
        self.visit("macro", "[data-chart]")
        card = loc("[data-chart]").first
        key = card.get_attribute("data-chart")
        original = json.loads((self.folder / "history.json").read_text(encoding="utf-8"))[key]
        bad = {**original, "values": original["values"][:-1] + [original["values"][-1] + 100]}
        retry = loc("#chart-retry")
        self.override["history"] = {key: bad}
        card.click()
        retry.wait_for()
        assert "맞지 않습니다" in loc("#chart-sub").inner_text()
        assert loc("#chart-plot svg").count() == 0
        self.override["history"] = {key: {**original, "dates": [original["dates"][-1]] * len(original["dates"])}}
        retry.click()
        retry.wait_for()
        assert loc("#chart-plot svg").count() == 0
        del self.override["history"]
        self.failed.add("history")
        retry.click()
        retry.wait_for()
        assert "HTTP 503" in loc("#chart-sub").inner_text()
        self.failed.remove("history")
        retry.click()
        loc("#chart-plot svg").wait_for()
        assert self.count["history"] == 4 and not retry.is_visible()
        self.check()
        p.keyboard.press("Escape")
        self.visit("flows", "#view .card")
        self.visit("calendar", "[data-month]")
        months = loc("[data-month]")
        start = months.first.get_attribute("data-month")
        months.last.click()
        assert months.first.get_attribute("data-month") != start
        months.first.click()
        assert months.first.get_attribute("data-month") == start
        collapsed = loc("#btn-menu").is_visible()
        if collapsed:
            loc("#btn-menu").click()
            p.keyboard.press("Escape")
            assert loc("#btn-menu").get_attribute("aria-expanded") == "false"
            loc("#btn-menu").click()
        loc('#tabs a[data-tab="industry"]').focus()
        p.keyboard.press("Enter")
        loc('#tabs [data-tab="industry"][aria-current="page"]').wait_for(state="attached")
        loc(".sm-map").wait_for()
        if collapsed:
            assert p.evaluate("document.activeElement.id") == "btn-menu"
            assert not loc("#tabs").is_visible()
        else:
            assert p.evaluate("document.activeElement.dataset.tab") == "industry"
        snapshot = json.loads((self.folder / "map.json").read_text())
        rows = snapshot["rows"]
        assert loc("[data-sm][aria-label]").count() == loc("#map-symbol option").count() == len(rows)
        symbol = rows[-1][snapshot["fields"].index("t")]
        loc("#map-symbol").select_option(symbol)
        loc("#map-symbol").focus()
        p.keyboard.press("Tab")
        p.keyboard.press("Enter")
        loc(".sm-tip").wait_for()
        assert p.evaluate("document.activeElement.dataset.sm") == symbol
        assert symbol in loc(".sm-tip").inner_text()
        p.keyboard.press("Escape")
        assert not loc(".sm-tip").is_visible()
        p.keyboard.press("Tab")
        assert not p.evaluate("document.activeElement.hasAttribute('data-sm')")
        self.check()
        for key in ("data-map-p", "data-heat", "data-chain-p"):
            for period in loc(f"[{key}]").evaluate_all("(a,k)=>a.map(e=>e.getAttribute(k))", key):
                button = loc(f'[{key}="{period}"]').first
                button.click()
                assert button.get_attribute("aria-pressed") == "true", (key,period)
                assert loc("#map-symbol").input_value() == symbol
                self.check()

    def search(self):
        loc = self.page.locator
        self.visit("opportunities", "#pick45")
        for view, kind, scope in [("new","scan","scan-field"), ("hidden","discover","discover")]:
            loc(f"[data-scan-view={view}]").click()
            loc(f"[data-{scope}=scope]").select_option("all")
            if view == "hidden":
                loc("[data-discover=signal]").select_option("all")
                loc("[data-discover=base]").select_option("all")
            field = loc(f"#{kind}-query")
            key = "data-" + kind + "-save"
            buttons = loc(f"[{key}]")
            ticker = buttons.first.get_attribute(key)
            field.fill("NO_MATCH_999")
            assert buttons.count() == 0
            field.fill(ticker)
            chosen = loc(f'[{key}="{ticker}"]')
            chosen.click()
            assert chosen.get_attribute("aria-pressed") == "true"
            loc(f"[data-{scope}=scope]").select_option("saved")
            assert buttons.count() == 1
            chosen.click()
            assert buttons.count() == 0
            self.check()

    def recovery(self, ticker):
        p, loc = self.page, self.page.locator
        self.failed = {"dashboard", "screener", "map", "hidden", "ai/" + ticker}
        self.visit("screener", "[data-retry-dashboard]")
        for name, retry, ready in [
            ("dashboard", "[data-retry-dashboard]", "#scr [data-retry-scr]"),
            ("screener", "[data-retry-scr]", "[data-sp]"),
            ("map", "#smap [data-scan-retry]", ".sm-map"),
            ("hidden", "[data-discover-retry]", "[data-discover-save]"),
        ]:
            if name == "map":
                self.visit("industry", retry)
            if name == "hidden":
                self.visit("opportunities", "[data-scan-view=hidden]")
                loc("[data-scan-view=hidden]").click()
            loc(retry).wait_for()
            self.failed.remove(name)
            loc(retry).click()
            loc(ready).first.wait_for()
            self.check()
        self.visit("stocks/" + ticker, "#fin [data-retry-stock]")
        loc("#multi [data-retry-stock]").wait_for()
        key = "ai/" + ticker
        assert self.count[key] == 1
        self.failed.remove(key)
        self.override[key] = {"ticker":ticker, "about":{"generated_at":"2000-01-01T00:00:00Z"}}
        loc("#fin [data-retry-stock]").click()
        loc("#fin").get_by_text("갱신 시각이 다릅니다", exact=False).wait_for()
        assert not loc("#calcout").count()
        del self.override[key]
        loc("#fin [data-retry-stock]").click()
        loc("#calcout").wait_for()
        loc("#multi [data-csv]").first.wait_for()
        assert self.count[key] == 3 and not loc("[data-retry-stock]").count()
        self.check()

    def empty_watchlist(self):
        self.override["dashboard"] = {**self.data, "stocks": {}}
        self.visit("stocks", "[data-retry-dashboard]")
        self.override["dashboard"]["watchlist"] = {"us": [], "kr": []}
        self.page.locator("[data-retry-dashboard]").click()
        self.page.locator("[data-add]").wait_for()
        assert self.page.get_by_text("등록한 종목이 없습니다.", exact=False).count() == 2
        self.check()
        self.visit("home", ".week-grid")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=SITE / "data")
    parser.add_argument("--chromium", help="Chromium executable (default: Playwright's browser)")
    parser.add_argument("--ticker", default="NVDA", help="US watchlist company with positive FCF")
    parser.add_argument("--widths", type=int, nargs="+", default=[1280,390])
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions for this test.")
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=args.chromium)
        for width in args.widths:
            smoke = Snapshot(browser, args.data, width)
            smoke.markets()
            smoke.stocks()
            smoke.dialogs(args.ticker)
            smoke.search()
            smoke.page.context.close()
            recovery = Snapshot(browser, args.data, width)
            recovery.recovery(args.ticker)
            recovery.page.context.close()
            empty = Snapshot(browser, args.data, width)
            empty.empty_watchlist()
            empty.page.context.close()
            print(f"{width}px · 전체 탭, {len(smoke.data['stocks'])}종목, 개인 기록, 탐색, 복구 통과", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
