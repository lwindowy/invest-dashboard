"""Test a complete Pages snapshot in isolated Chromium contexts without external requests.

python tests/browser_smoke.py --data site/data [--chromium /usr/bin/chromium]
"""
import argparse
import csv
import io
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
        self.visit("stocks/%", "#watch-add")
        assert loc("[data-add]").is_hidden()
        watch = self.data["watchlist"]
        items = watch["us"] + watch["kr"]
        assert loc(".watch-row").count() == len(items)
        loc("[data-watch-scope=kr]").click()
        assert loc(".watch-row").count() == len(watch["kr"])
        loc("[data-watch-scope=all]").click()
        loc("#watch-sort").select_option("change_pct")
        names = loc(".watch-row .stock-name a")
        normal = [s for s in watch["us"] if s.get("change_pct") is not None and not s.get("error")]
        if normal:
            for select in (max, min):
                top = select(normal, key=lambda s:s["change_pct"])
                assert names.first.get_attribute("href") == "#stocks/" + top["ticker"]
                loc("#watch-order").click()
        loc("#watch-sort").select_option("market_cap")
        assert loc(".watch-row").first.locator("[role=cell]").last.is_visible()
        loc("#watch-sort").select_option("")
        assert names.first.get_attribute("href") == "#stocks/" + items[0]["ticker"]
        loc("#watch-add").click()
        loc("[name=ticker]").fill("brk-b")
        loc("[name=name]").fill("예시 & A")
        loc("#watch-query").fill(items[0]["ticker"].lower())
        assert names.first.get_attribute("href") == "#stocks/" + items[0]["ticker"]
        loc("#watch-query").fill("no-matching-watchlist-query")
        loc("[data-watch-reset]").click()
        loc("[data-act=edit]").click()
        loc("[data-act=edit]").click()
        assert loc("[name=ticker]").input_value() == "brk-b"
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
        loc("#watch-add").wait_for()
        assert not loc(f'.stock-name a[href="#stocks/{second}"]').count()
        loc("[data-watch-scope=fav]").click()
        assert names.count() == 1 and names.first.get_attribute("href") == "#stocks/" + first
        loc("[data-watch-scope=all]").click()
        self.check()
        for ticker in self.data["stocks"]:
            self.visit("stocks/" + ticker, f'#fin[data-t="{ticker}"]')
            loc("#calc p").first.wait_for()
            assert not loc("[data-retry-stock]").count(), ticker
            self.check()

    def watch_research(self, ticker):
        """Filtering, opening, live reloading, calculation and first quote outages."""
        book = self.data.get("watchResearch") or {}
        if ticker not in book.get("items", {}):
            return
        p, loc = self.page, self.page.locator
        self.visit("stocks", "#wr-queue summary")
        assert not loc("#wr-queue details[open]").count()
        loc("#wr-queue summary").click()
        anchors = loc("#wr-queue .wr-list a")
        assert anchors.count() == len(book["items"])
        loc("[data-watch-scope=kr]").click()
        assert anchors.count() == len(self.data["watchlist"]["kr"])
        loc("[data-watch-scope=all]").click()
        loc("#watch-query").fill(ticker.lower())
        href = f"#stocks/{ticker}/research"
        assert anchors.count() == loc(".watch-row").count()
        loc(f'#wr-queue a[href="{href}"]').click()
        loc("#wr-note[open]").wait_for()
        assert p.url.endswith(href)
        self.check()
        self.visit("stocks/" + ticker, "#wr-note summary")
        assert not loc("#wr-note[open]").count()
        loc("#wr-note>summary").click()
        loc("#wr-note details").evaluate_all("els=>els.forEach(e=>e.open=true)")
        self.check()
        assert "24시간" in loc("#wr-note").inner_text()
        assert loc("#wr-note .wr-version").count() == len(book["items"][ticker]["history"])
        inside = loc('#wr-note a[href^="#"]')
        cik = self.data.get("marketResearch", {}).get("watch", {}).get(ticker)
        assert inside.count() == int(bool(cik))
        if cik:
            assert inside.get_attribute("href") == f"#opportunities/review/market/company/{ticker}/{cik}"
        assert loc('#wr-note a:not([href^="#"])').evaluate_all(
            "els=>els.every(a=>a.protocol==='https:' && a.rel.includes('noopener'))")
        calc = loc("#wr-note .wr-calc")
        if calc.count():
            fields = calc.locator("input")
            before = calc.locator("output").inner_text()
            fields.nth(0).fill("25")
            fields.nth(1).fill("-100")
            assert "허용" in calc.locator("output").inner_text()
            fields.nth(1).fill("3")
            assert "3년 누적" in calc.locator("output").inner_text() != before
            fields.nth(1).blur()
        later = (dt.datetime.fromisoformat(self.data["generated_at"]) + dt.timedelta(minutes=30)).isoformat()
        self.override["dashboard"] = {**self.data, "generated_at": later}
        p.evaluate("window.refresh()")
        loc("#apply-update").wait_for()
        assert loc("#wr-note[open]").count()
        if calc.count():
            assert calc.locator("input").nth(1).input_value() == "3"
        loc("#apply-update").click()
        loc("#apply-update").wait_for(state="hidden")
        self.check()
        del self.override["dashboard"]
        for t, record in book["items"].items():
            self.visit("stocks/" + t + "/research", "#wr-note[open]")
            loc("#wr-note details").evaluate_all("els=>els.forEach(e=>e.open=true)")
            self.check()
            if record.get("report"):
                assert loc("#wr-note .wr-progress").count() == 1
        # One issuer, first refresh, no chart. A report is still usable.
        row = dict(ticker=ticker, market="us", name=ticker, price=None, error=True, currency="USD")
        self.override["dashboard"] = {**self.data, "stocks": {}, "watchlist": {"us": [row], "kr": []},
                                      "watchResearch": {**book, "items": {ticker: book["items"][ticker]}}}
        self.visit("stocks/" + ticker + "/research", "#wr-note[open]")
        p.reload()
        loc("#wr-note[open]").wait_for()
        assert loc("#view").get_by_text("가격을 받지 못했습니다", exact=False).count()
        assert not loc("#calcout").count()
        loc("#view .back").first.click()
        loc("#wr-queue summary").wait_for()
        self.check()
        self.override.clear()

    def dialogs(self, ticker):
        p, loc = self.page, self.page.locator
        self.visit("stocks/" + ticker, f'#fin[data-t="{ticker}"]')
        loc("#calcout").wait_for()
        self.outline("종목 분석 항목")
        assert loc("#stock-change").input_value() == ticker
        loc(".stock-sources summary").click()
        assert loc(".stock-sources a").count() >= 4
        if loc("[data-quality-jump]").count():
            loc("[data-quality-jump]").click()
            assert p.evaluate("document.activeElement.closest('.card').contains(document.getElementById('quality'))")
        if loc("#stock-news").count():
            loc("[data-calc=years]").fill("7")
            p.evaluate("window.activeChart = document.querySelector('#tv')")
            loc("[data-nimp='12']").click()
            loc("[data-ntype]").select_option("실적")
            assert loc("[data-calc=years]").input_value() == "7"
            assert p.evaluate("window.activeChart === document.querySelector('#tv')")
            assert loc(".stock-sources[open]").count()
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
        loc("#journal-query").fill("로컬 검증용 가설")
        assert loc(".journal-entry").count() == 1
        loc("#journal-query").fill("non-matching-query")
        assert not loc(".journal-entry").count()
        loc("#journal-reset").click()
        assert loc(".journal-entry").count() == 1
        loc("#journal-filter").select_option("archive")
        assert not loc(".journal-entry").count()
        loc("#journal-reset").click()
        loc("#journal-backup summary").click()
        with p.expect_download() as download:
            loc("#journal-export").click()
        payload = download.value.path().read_bytes()
        before = p.evaluate("t => localStorage.getItem('hypothesis.v1.'+t)", ticker)
        loc("#journal-file").set_input_files(dict(name="restore.json", mimeType="application/json", buffer=payload))
        loc("#journal-status").filter(has_text="기존 기록 유지 1곳").wait_for()
        assert loc("#journal-restore").is_disabled()
        assert p.evaluate("t => localStorage.getItem('hypothesis.v1.'+t)", ticker) == before
        self.check()
        self.visit("opportunities", "#od-tools")
        loc("#od-tools").click()
        loc("#pick45").select_option(ticker)
        loc("[data-scenario45='']").click()
        loc("[data-record45]:enabled").click()
        assert "저장했습니다" in loc(".sc-msg").inner_text()
        self.check()
        p.keyboard.press("Escape")
        loc("#od-picker[open] [data-ct-open]").click()
        loc("#catalysts").wait_for()
        assert loc("#catalysts").evaluate("box=>box.contains(document.activeElement)")
        assert not loc("dialog[open]").count()

    def overview(self):
        page, loc = self.page, self.page.locator
        self.visit("home", "#week-hyp")
        assert loc(".week-days > span").count() == 7
        assert loc(".week-days .today").count() == 1
        review = self.data.get("dailyReview") or {}
        if review.get("paused"):
            assert review["paused"] in loc(".week-discoveries").inner_text()
        if loc(".week-study summary").count():
            loc(".week-study summary").click()
            loc(".week-study .sector-story").wait_for()
            self.check()
        if loc(".rd-home").count():
            number = loc(".queue-title strong").inner_text().removesuffix("곳")
            loc(".rd-home").click()
            loc("#rd-count").wait_for()
            assert loc("#rd-count").inner_text() == number
            page.go_back()
            loc("#week-hyp").wait_for()
        assert self.count["history"] == 0
        if loc(".week-quote[data-chart]").count():
            quote = loc(".week-quote[data-chart]").first
            quote.click()
            loc("#chart-plot svg").wait_for()
            assert self.count["history"] == 1
            page.keyboard.press("Escape")
            assert quote.evaluate("q => document.activeElement===q")
        assert loc('#tabs .tab').all_text_contents() == ["홈", "시장", "기회 발굴", "종목", "캘린더", "내 기록"]
        loc('#page-actions a[href="#market"]').click()
        loc('#tabs [data-tab=market][aria-current]').wait_for(state="attached")
        loc(".regime-grid").wait_for()
        self.outline("시장 항목")
        if loc("[data-bsort]").count():
            sort = loc("[data-bsort]").first
            for marker in ("▼", "▲", ""):
                sort.click()
                assert sort.evaluate("s => document.activeElement===s")
                assert sort.get_attribute("aria-pressed") == str(bool(marker)).lower()
                if marker:
                    assert marker in sort.inner_text()
        loc('.market-switch a[href="#market/macro"]').click()
        loc(".market-switch [href='#market/macro'][aria-current]").wait_for()
        loc('.market-switch a[href="#market/flows"]').click()
        loc(".market-switch [href='#market/flows'][aria-current]").wait_for()
        loc('.brand').click()
        loc("#week-hyp").wait_for()
        self.check()

    def outline(self, label):
        page, loc = self.page, self.page.locator
        nav = loc(".page-outline")
        assert nav.get_attribute("aria-label") == label
        address = page.url
        for button in nav.locator("button:not(.outline-top)").all():
            button.focus()
            page.keyboard.press("Enter")
            assert page.url == address
            assert button.get_attribute("aria-current") == "location"
            assert page.evaluate("""() => {
              const target=document.activeElement.closest('.jump-target');
              if (!target) return false;
              const r=target.getBoundingClientRect();
              return r.top>=document.querySelector('.page-outline').getBoundingClientRect().bottom-1 && r.top<innerHeight;
            }"""), (label, button.inner_text())
        nav.locator(".outline-top").click()
        assert page.evaluate("scrollY===0 && document.activeElement.id==='view'")
        self.check()

    def indicators(self):
        loc = self.page.locator
        self.outline(loc("#page-title").inner_text() + " 항목")
        items = loc("[data-board] [data-indicator]")
        assert items.count() == loc("#metric-select option").count() - 1 > 0
        for i in (0, items.count() - 1):
            loc("#metric-select").select_option(str(i))
            assert items.nth(i).evaluate("""el => el.contains(document.activeElement)
                && (document.activeElement.tagName!=='BUTTON' || document.activeElement.tabIndex===0)""")
        for summary in loc(".expectations summary").all():
            summary.click()
            assert summary.evaluate("el=>el.parentNode.open")
            self.check()
        loc(".outline-top").click()

    def screener(self):
        p, loc = self.page, self.page.locator
        self.visit("screener", "[data-sp]")
        rows = json.loads((self.folder / "screener.json").read_text())["rows"]
        result = loc("#scr-list a")
        assert result.count() == min(len(rows), 20)
        if len(rows) > 20:
            loc('[data-scr-step="1"]').click()
            assert p.evaluate("document.activeElement.id==='scr-count'")
            assert result.count() == min(20, len(rows) - 20)
            with p.expect_download() as download:
                loc("[data-csv=scr]").click()
            text = download.value.path().read_text(encoding="utf-8-sig")
            body = list(csv.reader(io.StringIO(text)))[1:]
            assert len(body) == len(rows) and len(body[0]) == 34
            loc("[data-scr-all]").click()
            assert [r[0] for r in body] == result.all_inner_texts()
        if loc("[data-scr-more]").first.is_visible():
            loc("[data-scr-more]").first.click()
            assert loc(".scr-metric").first.is_visible()
            self.check()
        loc("#scr-sort").select_option("r3m")
        loc("#scr-order").click()
        assert loc("th[aria-sort=ascending] [data-ssort=r3m]").count()
        loc("#scr-query").fill(rows[0]["ticker"].lower())
        assert rows[0]["ticker"] in result.all_inner_texts()
        loc("#scr-query").fill("no_result_at_all")
        assert not result.count() and not loc("[data-csv=scr]").count()
        loc("[data-clear-screen]").first.click()
        loc("[data-sp='0']").click()
        assert loc("[data-sf=k]").count() == 2
        loc("[data-sf-add]").click()
        loc("[data-sf=k]").last.select_option("r1m")
        loc("[data-sf=v]").last.fill("-1")
        loc("[data-sf=v]").last.press("Tab")
        assert loc("[data-sf=v]").last.input_value() == "-1"
        loc("[data-sf-del]").last.click()
        loc("#scr-advanced>summary").click()
        loc('[data-discover=period][data-choice="2"]').click()
        loc('[data-discover=risk][data-choice="1"]').click()
        loc("[data-sonly=watch]").click()
        self.check()
        prefs = json.loads(p.evaluate("localStorage.scrPrefs"))
        assert (prefs["period"], prefs["risk"], prefs["only"]) == (2, 1, "watch")
        assert len(prefs["f"]) == 2
        assert "query" not in prefs
        p.reload()
        loc("[data-sonly=watch][aria-pressed=true]").wait_for()
        assert loc("#scr-advanced summary b").inner_text() == "중기 · 저위험"
        loc("[data-clear-screen]").first.click()
        assert result.count() == min(len(rows), 20)
        self.check()

    def calendar(self):
        p, loc = self.page, self.page.locator
        self.visit("calendar", "[data-month]")
        self.outline("캘린더 항목")
        assert loc(".cal .days").is_visible()
        loc("[data-step=today]").click()
        assert p.evaluate("document.activeElement.dataset.step") == "today"
        default = loc("#month-list .event").count()

        def exported():
            download = loc("[data-ical]")
            if not download.count() or download.is_disabled():
                return ""
            with p.expect_download() as result:
                download.click()
            return result.value.path().read_text(encoding="utf-8")

        original = exported()
        today = self.data["generated_at"][:10]
        loc("#cal-create").click()
        form = loc(".milestone-form")
        form.locator("[name=title]").fill("일정 내보내기 테스트")
        form.locator("[name=date]").fill(today)
        form.locator("[name=url]").fill("https://example.com/test")
        form.locator("[type=submit]").click()
        assert loc("#month-list .event").count() == default + 1
        loc(f'[data-cal-day="{today}"]').click()
        assert "일정 내보내기 테스트" in loc("#cal-agenda").inner_text()
        self.check()
        assert not loc("#include-local").is_checked()
        assert exported() == original
        loc("#include-local").check()
        included = exported()
        assert "일정 내보내기 테스트" in included and "example.com/test" not in included
        assert included.count("BEGIN:VEVENT") == original.count("BEGIN:VEVENT") + 1
        loc("[data-cal-clear]").click()
        assert not loc("[data-cal-day][aria-pressed=true]").count()
        loc("#cal-filter").click()
        loc("[data-kind=IPO]").click()
        assert not loc("#include-local").count()
        assert loc("#month-list .event").count() == default
        loc("[data-cal-reset]").click()
        assert not loc("#include-local").is_checked()
        for mode in ("plans", "past", "macro", "upcoming"):
            loc(f"[data-ct-mode={mode}]").click()
            assert p.evaluate("document.activeElement.dataset.ctMode") == mode
            self.check()
        loc("#month-list [data-milestone]").click()
        form.locator("[name=title]").fill("일정 수정 테스트")
        form.locator("[type=submit]").click()
        assert "일정 수정 테스트" in loc("#month-list").inner_text()
        loc("#month-list [data-milestone]").click()
        p.once("dialog", lambda d: d.accept())
        form.locator("[data-remove]").click()
        assert loc("#month-list .event").count() == default
        assert exported() == original
        self.check()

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
        self.indicators()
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
        self.indicators()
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
        loc('#tabs a[data-tab="market"]').focus()
        p.keyboard.press("Enter")
        loc('#tabs [data-tab="market"][aria-current="page"]').wait_for(state="attached")
        loc(".regime-grid").wait_for()
        if collapsed:
            assert p.evaluate("document.activeElement.id") == "btn-menu"
            assert not loc("#tabs").is_visible()
        else:
            assert p.evaluate("document.activeElement.dataset.tab") == "market"
        loc(".market-switch [href='#market/industry']").focus()
        p.keyboard.press("Enter")
        loc(".sm-map").wait_for()
        assert loc(".market-switch [aria-current]").inner_text() == "산업 지도"
        self.outline("산업 항목")
        snapshot = json.loads((self.folder / "map.json").read_text())
        rows = snapshot["rows"]
        sectors = Counter(row[snapshot["fields"].index("s")] for row in rows)
        assert loc("#map-sector option").count() == len(sectors) + 1
        for name, count in sectors.items():
            loc("#map-sector").select_option(name)
            assert loc("[data-sm]").count() == loc("#map-symbol option").count() == count
            assert sum(map(int, loc(".sm-totals b").all_text_contents())) == count
        loc("#map-sector").select_option("")
        if loc("#map-zoom").count():
            for zoom in (False, True, False):
                if (loc("#map-zoom").get_attribute("aria-pressed") == "true") != zoom:
                    loc("#map-zoom").click()
                assert loc("#smap .scroll-x").evaluate("e=>e.scrollWidth>e.clientWidth") == zoom
                self.check()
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
        chain = loc("[data-chain-p]").last
        chain.click()
        assert chain.evaluate("e=>e===document.activeElement")
        assert loc("#map-symbol").input_value() == symbol

    def review(self):
        p, loc = self.page, self.page.locator
        self.visit("opportunities/review", "#rd-query")
        narrow = p.viewport_size["width"] <= 820
        desk = self.data.get("dailyReview") or {}
        entries = {r["ticker"] for k in ["queue", "conditional"] for r in desk.get(k, []) if r.get("acc")}
        rows = loc("[data-rd-ticker]")
        assert rows.count() == len(entries)
        assert not loc("#scan-panel, #opportunities, #weekly-audit").count()
        if not entries:
            return
        first = rows.first.get_attribute("data-rd-ticker")
        loc("#rd-query").fill("NO_MATCH_999")
        assert rows.count() == 0
        loc("#rd-query").fill(first.lower())
        row = loc(f'[data-rd-ticker="{first}"]')
        row.click()
        detail = loc("#rd-detail")
        detail.wait_for()
        detail.locator("[data-rd=save]").click()
        assert detail.locator("[data-rd=save]").get_attribute("aria-pressed") == "true"
        detail.locator("[data-rd=evidence]").click()
        loc("#rd-body .rd-title").wait_for()
        assert first in loc("#rd-body").inner_text()
        self.check()
        p.keyboard.press("Escape")
        if narrow:
            p.go_back()
            loc("#rd-query").wait_for()
            assert p.evaluate("document.activeElement.dataset.rdTicker") == first
        assert loc("#rd-query").input_value() == first.lower()
        loc("#rd-query").fill("")
        loc("#rd-kept").click()
        assert rows.count() == 1
        row.click()
        loc("[data-rd=save]").click()
        loc("#rd-query").wait_for()
        assert rows.count() == 0
        loc("#rd-kept").click()
        if len(entries) > 1 and not narrow:
            self.visit("opportunities/review/" + first, f'#rd-firms [data-rd-ticker="{first}"][aria-pressed=true]')
            rows.first.focus()
            p.keyboard.press("ArrowDown")
            assert rows.nth(1).get_attribute("aria-pressed") == "true"
            assert urlsplit(p.url).fragment == "opportunities/review"
            self.visit("opportunities/review/" + first, f'#rd-firms [data-rd-ticker="{first}"][aria-pressed=true]')
            loc("#rd-query").fill("NO_MATCH_999")
            assert not rows.count() and urlsplit(p.url).fragment == "opportunities/review"
            loc("#rd-query").fill("")
        loc("#rd-filter").click()
        loc("#rd-sort").select_option("growth")
        loc("#rd-apply").click()
        assert rows.count() == len(entries)
        loc("#rd-filter").click()
        loc("#rd-reset").click()
        loc("[data-od-view=history]").click()
        loc("#od-history").wait_for()
        loc("#kr-disclosure summary").first.click()
        self.check()
        loc("[data-od-view=explore]").click()
        loc("[data-scan-view=old]").click()
        loc("#opportunities").wait_for()
        self.check()

    def market_discovery(self):
        p, loc = self.page, self.page.locator
        m = self.data.get("marketResearch", {})
        lab = 'opportunities/history/market'
        desk = 'opportunities/review/market'
        self.visit(lab, '#mk [data-m-stats] h3')
        assert not self.count['market-research'] and not self.count['market-list']
        for months in (6,12,36):
            loc(f'[data-m-horizon="{months}"]').click()
            for group in ('discountTurn','sustained','room','union','candidate','basket'):
                loc('[data-m-cohort]').select_option(group)
                self.check()
        loc('.mk-flow summary').click()
        for group in ('peers','selected','grid','slower'):
            loc('[data-m-group]').select_option(group)
            self.check()
        loc('[data-m-demand-study] a[href*="slower/expanding/36"]').click()
        loc('[data-m-record]').first.wait_for()
        assert loc('[data-m-filter=flow]').input_value()=='slower'
        assert loc('[data-m-filter=cycle]').input_value()=='expanding'
        loc('[data-m-record] summary').first.click()
        assert '매출 성장 10% 미만' in loc('.mk-case[open]').inner_text()
        self.visit(lab, '#mk [data-m-stats] h3')
        loc('[data-m-first]').evaluate("el=>el.closest('details').open=true")
        loc('[data-m-first] a[href*="/paired/"]').click()
        loc('[data-m-record]').first.wait_for()
        assert loc('[data-m-filter=timing]').input_value()=='paired'
        loc('[data-m-record] summary').first.click()
        assert loc('.mk-case[open] [data-m-pair]').count()
        assert loc('.mk-case[open] .mk-table a[href*="sec.gov"]').count()>=4
        self.check()
        self.visit(lab,'#mk [data-m-stats] h3')
        loc('[data-m-first]').evaluate("el=>el.closest('details').open=true")
        loc('[data-m-spending] a[href*="/first/extra"]').click()
        loc('[data-m-record]').first.wait_for()
        assert loc('[data-m-filter=scope]').input_value()=='extra'
        loc('[data-m-record] summary').first.click()
        assert loc('.mk-case[open] [data-m-outlay]').count() and '잉여현금' in loc('.mk-case[open]').inner_text()
        self.check()
        self.visit(lab+'/recovery','[data-m-recovery-study]')
        loc('[data-m-recovery-study] a[href$="/later-turn"]').click()
        loc('[data-m-record]').first.wait_for()
        assert loc('[data-m-filter=result]').input_value()=='later-turn'
        loc('[data-m-record] summary').first.click()
        assert loc('.mk-case[open] [data-m-recovery]').count() and '흑자 전환' in loc('.mk-case[open]').inner_text()
        self.check()
        self.visit(lab,'#mk [data-m-stats] h3')
        loc('[data-m-kind]').select_option('loss')
        loc('.mk-case summary').first.click()
        assert loc('.mk-case[open] a[href*="sec.gov"]').count()
        loc('#mk .mk-sheet').evaluate_all("xs=>xs.forEach(x=>x.open=true)")
        self.check()
        loc('.mk-audit-link').click()
        loc('[data-m-record]').first.wait_for()
        loc('[data-m-filter=result]').select_option('missed')
        loc('[data-m-filter=sort]').select_option('high')
        assert loc('[data-m-record]').count()
        loc('[data-m-record] summary').first.click()
        assert loc('.mk-case[open] a[href*="sec.gov"]').count()
        with p.expect_download() as download:
            loc('[data-csv="mk-records"]').click()
        with download.value.path().open(encoding='utf-8-sig') as handle:
            rows = list(csv.DictReader(handle))
        assert len(rows)>0 and all(float(r["수익률 %"])>=400 and not r["저평가 순위"] for r in rows)
        loc('[data-m-filter=q]').fill(rows[0]["CIK"])
        self.check()
        loc('[data-m-switch]').click()
        loc('[data-m-filter=months] option[value="60"]').wait_for(state="attached")
        assert loc('[data-m-filter=months]').input_value() == "60"
        loc('[data-m-filter=result]').select_option("missing")
        assert loc('[data-m-record]').count()
        loc('.mk-nav a[href$="/vintage"]').click()
        loc('[data-m-horizon="60"][aria-pressed="true"]').wait_for()
        loc('[data-m-horizon="36"]').click()
        loc('[data-m-kind]').select_option("miss")
        loc('.mk-case summary').first.click()
        assert loc('.mk-case[open] a[href$="index.html"]').count()
        loc('[data-m-switch]').click()
        loc('[data-m-horizon="6"]').wait_for()
        assert loc('[data-m-horizon="36"]').get_attribute("aria-pressed")=="true"
        self.check()
        loc('[data-m-transitions]').evaluate("e=>e.closest('details').open=true")
        loc('[data-m-transition]').select_option("2")
        assert "ETRN → EQT" in loc('[data-m-transition-case]').inner_text()
        assert loc('[data-m-transition-case] a[href*="sec.gov"]').count()==4
        with p.expect_download() as download:
            loc('[data-csv="mk-transitions"]').click()
        with download.value.path().open(encoding='utf-8-sig') as handle:
            additions=list(csv.DictReader(handle))
        assert len(additions)==75 and sum(bool(x["세 목록"]) for x in additions)==4
        self.check()
        loc('.mk-nav a[href$="/portfolio"]').click()
        loc('[data-m-account]').select_option('union')
        assert '$195.10' in loc('.mk-balance').inner_text()
        loc('[data-m-quarter]').select_option('0')
        loc('[data-m-assume]').select_option('loss')
        assert '$184.35' in loc('.mk-balance').inner_text()
        loc('.mk-account .mk-refine summary').click()
        assert "ATRS" in loc('.mk-account .mk-refine').inner_text()
        loc('[data-m-inspect] details').evaluate_all("xs=>xs.forEach(x=>x.open=true)")
        self.check()
        for kind,n in (('positions',637),('account',16)):
            with p.expect_download() as download:
                loc(f'[data-csv="mk-{kind}"]').click()
            with download.value.path().open(encoding='utf-8-sig') as handle:
                rows=list(csv.DictReader(handle))
            assert len(rows)==n
            if kind=='account':
                assert round(float(rows[-1]['잔액 USD']),2)==184.35
        loc('.mk-nav a[href$="/follow"]').click()
        loc('[data-m-track]').wait_for()
        for k in ("ledger","turnLedger","growthLedger"):
            loc(f'[data-m-strategy="{k}"]').click()
            assert loc(f'[data-m-strategy="{k}"]').get_attribute("aria-pressed")=="true"
            self.check()
        if m.get("initialLedger"):
            loc('.mk-initial summary').click()
            with p.expect_download() as download:
                loc('[data-csv="mk-first"]').click()
            with download.value.path().open(encoding='utf-8-sig') as handle:
                initial=list(csv.DictReader(handle))
            first=[x for run in m["initialLedger"].values() for x in run["selected"]]
            assert len(initial)==len(first)==len({x["CIK"] for x in initial})
            assert {int(x["CIK"]) for x in initial if x["첫 판정"]!="미선정"}=={
                x["cik"] for x in first if x["flags"] & 15
            }
            assert all(not x["가격 수익률 %"] for x in initial if x["상태"]!="확인")
            loc('[data-initial-term]').select_option("36")
            loc('[data-initial-scope]').select_option('miss')
            loc('[data-initial-industry]').select_option(index=1)
            self.check()
        if not m.get("digest"):
            self.visit(desk,'[data-m-retry]')
            return
        legacy = desk + ('/sic' if m.get('business') else '')
        self.visit(legacy,"#mk .mk-controls")
        if loc(".mk-demand").count():
            loc(".mk-demand summary").click()
            self.check()
            with p.expect_download() as download:
                loc('[data-csv="mk-drivers"]').click()
            with download.value.path().open(encoding='utf-8-sig') as handle:
                links=list(csv.DictReader(handle))
            assert len(links)==loc('.mk-demand li').count()
            loc('[data-m-demand=slower]').click()
            assert loc('[data-m-mode=all]').get_attribute('aria-pressed')=='true'
            if loc('[data-m-ticker]').count():
                with p.expect_download() as download:
                    loc('[data-csv="mk-current"]').click()
                with download.value.path().open(encoding='utf-8-sig') as handle:
                    cases=list(csv.DictReader(handle))
                assert cases and all(x["구매 흐름"]=="확장" and x["자체 매출 성장 10% 미만 확인"] for x in cases)
            loc('[data-m-reset]').first.click()
        loc(".mk-distribution summary").click()
        self.check()
        assert loc("[data-m-target=all]").count()==m["sectors"]
        if loc("[data-m-coverage]").count():
            with p.expect_download() as download:
                loc('[data-csv="mk-coverage"]').click()
            with download.value.path().open(encoding='utf-8-sig') as handle:
                reference=list(csv.DictReader(handle))
            assert 450<=len(reference)<=550
            assert len({r["CIK"] for r in reference})==len(reference)
            assert all(r["같은 종목 확인"]=="확인" or
                       (r["기본 비교"]=="보류" and not r["저평가 순위"]) for r in reference)
        with p.expect_download() as download:
            loc('[data-csv="mk-industries"]').click()
        with download.value.path().open(encoding='utf-8-sig') as handle:
            sector_rows=list(csv.DictReader(handle))
        for title, expected in (("저평가",m["count"].get("candidate",0)),("전환",m["relative"]),("전체",m["total"]),
                                ("비교",m["comparable"]),("성장",m["room"]),("중복 제외",m["unique"])):
            assert sum(int(x[title]) for x in sector_rows)==expected
        sector=loc("[data-m-target=all]").first
        name=sector.get_attribute("data-m-sector")
        sector.click()
        assert loc("[data-m-field=sector]").input_value()==name
        assert loc('[data-m-mode=all]').get_attribute('aria-pressed')=='true'
        loc('[data-m-reset]').first.click()
        if m.get("buckets"):
            assert self.count['market-list']==1 and not self.count['market-research']
            assert not any(x.startswith('market-detail-') for x in self.count)
        if m.get("unique"):
            loc('[data-m-field=type]').select_option('union')
            with p.expect_download() as download:
                loc('[data-csv="mk-current"]').click()
            with download.value.path().open(encoding='utf-8-sig') as handle:
                combined=list(csv.DictReader(handle))
            assert len(combined)==m["unique"]==len({r["종목"] for r in combined})
            assert all(r["선정 목록"] for r in combined)
            loc('[data-m-combined]').click()
            loc('[data-m-stats] h3').wait_for()
            assert loc('[data-m-cohort]').input_value()=='union'
            assert '265건' in loc('[data-m-stats]').inner_text()
            loc('[data-m-switch]').click()
            loc('[data-m-horizon="60"]').click()
            assert '188건' in loc('[data-m-stats]').inner_text()
            self.check()
            self.visit(legacy,"#mk .mk-controls")
        loc('[data-m-mode=early]').click()
        loc('[data-m-more]').click()
        self.check()
        loc('[data-m-losses]').click()
        assert loc('[data-m-field=type]').input_value()=='preProfit'
        loc('[data-m-field=type]').select_option('belowSales')
        assert loc('[data-m-mode=all]').get_attribute('aria-pressed')=='true'
        self.check()
        loc('[data-m-mode=all]').click()
        loc('[data-m-field=query]').fill("Z.Q9N")
        assert loc('[data-m-skipped="Z-Q9N"]').count()==1
        loc('[data-m-field=query]').fill("")
        loc('[data-m-page="1"]').click()
        row = loc('[data-m-ticker]').first
        t=row.get_attribute("data-m-ticker")
        loc('[data-m-field=query]').fill(t.lower())
        loc(f'[data-m-ticker="{t}"]').click()
        loc('[data-m-save]').wait_for()
        if m.get("buckets"):
            assert sum(n for k,n in self.count.items() if k.startswith('market-detail-'))==1
        before=loc('[data-m-save]').get_attribute('aria-pressed')
        loc('[data-m-save]').click()
        assert before!=loc('[data-m-save]').get_attribute('aria-pressed')
        loc('#mk .mk-sheet').evaluate_all("xs=>xs.forEach(x=>x.open=true)")
        self.check()
        loc(f'.mk-back a[href="#{legacy}"]').click()
        loc('[data-m-field=query]').wait_for()
        assert loc('[data-m-field=query]').input_value()==t.lower()
        self.visit(desk+'/company/'+t+'/0','#mk .mk-block a')
        assert not loc('[data-m-save]').count()
        if m.get("buckets"):
            self.override['market-list']={"version":1,"digest":"wrong"}
            p.reload()
            loc('[data-m-retry]').wait_for()
            del self.override['market-list']
            loc('[data-m-retry]').click()
            loc('[data-m-retry]').wait_for(state="detached")
            loc(f'#mk .mk-block a[href="#{desk}"]').wait_for()
            assert not loc('[data-m-retry]').count()
        if m.get("watch"):
            ticker,cik=next(iter(m["watch"].items()))
            card=f"{desk}/company/{ticker}/{cik}"
            self.visit(f"stocks/{ticker}/research","#wr-note[open] .wr-cross a")
            assert loc(".wr-cross a").first.get_attribute("href")=="#"+card
            loc(".wr-cross a").first.click()
            loc(f'#mk a[href="#stocks/{ticker}/research"]').wait_for()
            loc('#mk .mk-sheet').evaluate_all("xs=>xs.forEach(x=>x.open=true)")
            self.check()
            event=dict(day=m["asof"],t=ticker,cik=cik,kind="caution",added=["4.01","4.02"],reason="notice")
            alerts=[event,dict(event,kind="left",reason="passed"),dict(event,kind="turn",stage="relative",signal="step")]
            self.override["dashboard"]={**self.data,"marketResearch":dict(m,events=alerts)}
            p.reload()
            self.visit("home/market",'[data-part=alerts] .alert a[href$="market/follow"]')
            loc('[data-part=alerts] .alert a[href$="market/follow"]').click()
            loc('[data-m-read]').wait_for()
            events=loc('[data-m-events]')
            assert '감사인 변경' in events.inner_text() and '순위나' in events.inner_text()
            loc('[data-m-read]').click()
            assert not loc('[data-m-read]').count()
            p.reload()
            events.wait_for()
            assert not loc('[data-m-read]').count()
            events.locator('a.ui-link').first.click()
            loc('.mk-issuer').wait_for()
            assert p.url.endswith(card+('/sic' if m.get('business') else ''))
            del self.override["dashboard"]
        self.visit(legacy,'[data-m-mode=room]')
        loc('[data-m-mode=room]').click()
        loc('[data-m-field=type]').select_option("operatingLoss")
        if loc('[data-m-ticker]').count():
            loc('[data-m-ticker]').first.click()
            loc('.mk-issuer').wait_for()
            loc('#mk .mk-sheet').evaluate_all("xs=>xs.forEach(x=>x.open=true)")
            box=loc('#mk [data-bridge=margin]')
            if box.count():
                assert box.locator('[name=margin]').input_value()=='0'
                assert '3년 누적' not in box.locator("output").inner_text()
                box.locator('[name=margin]').fill('4')
                assert '3년 누적' in box.locator("output").inner_text()
                box.locator('[data-rb-reset]').click()
                assert '3년 누적' not in box.locator("output").inner_text()
            self.check()
        self.check()

    def business_discovery(self):
        p, loc = self.page, self.page.locator
        m = self.data.get('marketResearch', {})
        desk = 'opportunities/review/market'
        lab = 'opportunities/history/market/business'
        self.visit(lab, '[data-bh-summary]')
        loc('[data-bh=group]').select_option('early')
        loc('[data-bh=first]').check()
        assert loc('[data-bh=first]').is_checked() and not loc('[data-bh-link=miss]').count()
        loc('[data-bh=first]').uncheck()
        loc('[data-bh-link=miss]').click()
        loc('[data-bh-records]').wait_for()
        assert loc('[data-bh=group]').input_value() == 'outside'
        assert loc('[data-bh=result]').input_value() == 'five'
        loc('.bs-h-record summary').first.click()
        self.check()
        with p.expect_download() as download:
            loc('[data-csv="bs-study"]').click()
        with download.value.path().open(encoding='utf-8-sig') as handle:
            records = list(csv.DictReader(handle))
        assert records and all(float(x['가격 변화 %']) >= 400 and
            '통과' not in (x['저평가'], x['초기 성장'], x['흑자 전환']) for x in records)
        loc('[data-bh-step="1"]').click()
        loc('[data-bh-audit] summary').click()
        with p.expect_download() as download:
            loc('[data-csv="bs-origin"]').click()
        with download.value.path().open(encoding='utf-8-sig') as handle:
            first = list(csv.DictReader(handle))
        missed = sum(int(x['5배 이상 누락']) for x in first)
        self.check()
        loc('[data-bh-origin=miss][data-sector=""]').click()
        assert loc('[data-bh=basis]').input_value() == 'origin'
        assert f'{missed:,}건' in loc('[data-bh-list] h3').inner_text()
        loc('[data-bh-audit] summary').click()
        loc('[data-bh=month]').select_option('12')
        assert loc('[data-bh-audit]').get_attribute('open') is not None
        loc('[data-bh-origin=all]').first.click()
        assert loc('[data-bh=sector]').input_value() and loc('[data-bh=group]').input_value() == 'all'
        loc('[data-bh=basis]').select_option('each')
        loc('[data-bh=era]').select_option('older')
        loc('[data-bh=month] option[value="60"]').wait_for(state='attached')
        loc('[data-bh=group]').select_option('all')
        loc('[data-bh=result]').select_option('missing')
        assert loc('.bs-h-record').count()
        loc('[data-bh=result]').select_option('exit')
        assert loc('.bs-h-record').count()
        self.check()
        self.visit(lab+'/follow', '[data-bh-follow]')
        if m.get('businessLedger'):
            loc('[data-bh=lane]').select_option('value')
            self.check()
        assert not self.count['market-research'] and not self.count['market-list']
        if not m.get('business') or not m.get('digest'):
            return
        self.visit(desk, '[data-bs-count]')
        if m.get('buckets'):
            assert self.count['market-list'] == 1 and not self.count['market-research']
            assert not any(x.startswith('market-detail-') for x in self.count)
        summary = m['business']
        loc('.bs-dist summary').click()
        with p.expect_download() as download:
            loc('[data-csv="bs-sectors"]').click()
        with download.value.path().open(encoding='utf-8-sig') as handle:
            sectors = list(csv.DictReader(handle))
        assert sum(int(x['기업']) for x in sectors) == m['total']
        assert sum(int(x['동종 비교']) for x in sectors) == summary['comparable']
        assert sum(int(x['중복 제외']) for x in sectors) == summary['selected']
        loc('[data-bs-sector]').first.click()
        assert loc('[data-bs-primary]').is_checked()
        assert loc('[data-bs-scope=all]').get_attribute('aria-pressed') == 'true'
        if loc('.bs-why summary').count():
            loc('.bs-why summary').click()
            assert '저평가' in loc('.bs-why').inner_text()
            self.check()
        loc('[data-bs-reset]').click()
        for k, n in summary['counts'].items():
            loc(f'[data-bs-lane={k}]').click()
            assert f"{n:,}곳" in loc('[data-bs-count]').inner_text()
            self.check()
        loc('[data-bs-reset]').click()
        if summary['selected']:
            with p.expect_download() as download:
                loc('[data-csv="bs-rows"]').click()
            with download.value.path().open(encoding='utf-8-sig') as handle:
                picks = list(csv.DictReader(handle))
            assert len(picks) == len({x['CIK'] for x in picks}) == summary['selected']
            assert all(x['선정 목록'] and x['주력 사업'] for x in picks)
        loc('[data-bs-field=query]').fill('Q99Z')
        assert loc('[data-bs-widen]').count()
        loc('[data-bs-widen]').click()
        loc('[data-bs-scope=all]').click()
        t = loc('[data-bs-company]').first.get_attribute('data-bs-company')
        loc('[data-bs-field=query]').fill(t.lower())
        loc(f'[data-bs-company={t}]').click()
        loc('[data-bs-checks]').wait_for()
        assert 'undefined' not in loc('#mk').inner_text()
        if m.get('buckets'):
            assert sum(v for k,v in self.count.items() if k.startswith('market-detail-')) == 1
        loc('#mk details').evaluate_all("xs=>xs.forEach(x=>x.open=true)")
        self.check()
        loc(f'.mk-back a[href="#{desk}"]').click()
        loc('[data-bs-field=query]').wait_for()
        assert loc('[data-bs-field=query]').input_value() == t.lower()
        loc(f'[data-bs-company={t}]').click()
        loc('.bs-context a[href*="/line/"]').first.click()
        loc('[data-bs-field=line]').wait_for()
        assert p.url.endswith('/line/'+loc('[data-bs-field=line]').input_value())
        self.check()

        # The first published snapshot may be delayed. Exercise populated
        # alerts, an exit reason, and a tracked position in a local overlay.
        book = json.loads((self.folder / ('market-list.json' if m.get('buckets') else 'market-research.json')).read_bytes())
        row = book['rows'][t]
        day = m['asof']
        choice = dict(t=t, cik=row['cik'], acc=row['acc'], industry='사업 예시',
                      lanes=['value','early'], priceMetric='pe', priceGap=-12)
        track = dict(observed=day, reference=day, expected=day, marked=day, selected=[choice],
                     positions={t:dict(entry=100, start=day, gain=5, drawdown=-4, observations=3, gaps=0),
                                'SPY':dict(start=day, gain=2), 'QQQ':dict(start=day, gain=1)})
        event = dict(day=day, t=t, cik=row['cik'], before=['value'], after=[], lost={'value':'hurdle'})
        simulated = dict(m, businessLedger={day[:7]:track}, businessChanges=[event])
        self.override['dashboard'] = {**self.data, 'marketResearch':simulated}
        p.reload()
        alert = '[data-part=alerts] .alert a[href$="/business/follow"]'
        self.visit('home/market', alert)
        loc(alert).click()
        loc('[data-bh-read]').wait_for()
        assert '필요 성장률 미달' in loc('[data-bh-events]').inner_text()
        loc('[data-bh=lane]').select_option('early')
        with p.expect_download() as download:
            loc('[data-csv="bs-follow"]').click()
        with download.value.path().open(encoding='utf-8-sig') as handle:
            history = list(csv.DictReader(handle))
        assert [x['종목'] for x in history] == [t,'SPY','QQQ']
        assert 'PER' in history[0]['선정 근거'] and float(history[0]['가격 변화 %']) == 5
        loc('[data-bh-read]').click()
        assert not loc('[data-bh-read]').count()
        p.reload()
        loc('[data-bh-events] details').wait_for()
        assert not loc('[data-bh-read]').count()
        self.check()
        del self.override['dashboard']

    def peers(self):
        p, loc = self.page, self.page.locator
        self.visit("opportunities/explore/old", "#opportunities")
        groups = (self.data.get("industry") or {}).get("groups", {})
        keys = loc("[data-sector-key]").evaluate_all("bs=>bs.map(b=>b.dataset.sectorKey)")
        if not keys:
            assert not groups
            return
        loc("#peer-sectors>summary").click()
        loc("#peer-options>summary").click()
        for key in keys:
            loc(f'[data-sector-key="{key}"]').click()
            rows = groups[key]["rows"]
            for i in range(-1, len(rows)):
                button = loc(f'[data-flow="{i}"]')
                button.click()
                assert button.get_attribute("aria-pressed") == "true"
                assert button.evaluate("b=>b===document.activeElement")
                expected = [m["symbol"] for j, row in enumerate(rows) if i in (-1, j)
                            for m in row["members"]]
                assert loc(".peer-row").evaluate_all("ds=>ds.map(d=>d.dataset.peer)") == expected
                self.check()
        loc(f'[data-sector-key="{keys[0]}"]').click()
        loc("[data-flow='-1']").click()
        first = loc(".peer-row").first
        if not first.count():
            return
        ticker = first.get_attribute("data-peer")
        first.locator(":scope>summary").focus()
        p.keyboard.press("Enter")
        first.locator(".op-review>summary").click()
        loc("[data-explore=exit]").select_option("2")
        assert loc(".peer-row[open] .op-review[open]").is_visible()
        assert first.get_attribute("data-peer") == ticker
        assert loc("[data-explore=exit]").evaluate("el=>el===document.activeElement")
        first.locator("[data-business]").click()
        loc(".business-body").wait_for()
        p.keyboard.press("Escape")
        loc("[data-lag]").click()
        assert loc("[data-lag]").get_attribute("aria-pressed") == "true"
        loc("[data-op-reset]").click()
        assert loc("[data-lag]").get_attribute("aria-pressed") == "false"
        assert loc("[data-explore=exit]").input_value() == "0"
        assert loc("#peer-options>summary").evaluate("el=>el===document.activeElement")
        self.check()

    def search(self):
        loc = self.page.locator
        self.visit("opportunities/explore", "[data-scan-view=new]")
        for view, kind, scope in [("new","scan","scan-field"), ("hidden","discover","discover")]:
            loc(f"[data-scan-view={view}]").click()
            loc(f"[data-{scope}=scope]").select_option("all")
            if view == "hidden":
                assert "성장 가속" in loc("#od-conditions").inner_text()
                loc("[data-od-filters]").click()
                loc("[data-discover=signal]").select_option("all")
                loc("[data-discover=base]").select_option("all")
                loc("[data-od-filters]").click()
                assert not loc("#od-conditions").text_content()
            field = loc(f"#{kind}-query")
            key = "data-" + kind + "-save"
            buttons = loc(f"[{key}]")
            ticker = buttons.first.get_attribute(key)
            pages = loc("[data-od-start]")
            if pages.count():
                def symbols():
                    return loc("[data-od-row]").evaluate_all("rows=>rows.map(r=>r.dataset.odRow)")

                first = symbols()
                pages.last.click()
                second = symbols()
                assert second and not set(first) & set(second)
                pages.first.click()
                assert symbols() == first
                loc(f"[data-{kind}-more]").click()
                assert symbols() == first + second
            field.fill("NO_MATCH_999")
            assert buttons.count() == 0
            field.fill(ticker)
            chosen = loc(f'[{key}="{ticker}"]')
            loc(".od-stock-link").first.click()
            loc(".od-stock-more:not([hidden]) [data-business]").first.wait_for()
            # An opened detail spanning hidden columns would squeeze the entire mobile table.
            self.page.evaluate("document.fonts.ready")
            assert loc(".od-market-table").evaluate("""table=>{
                const cols = [...table.querySelectorAll('thead th')].filter(el=>el.clientWidth);
                const expanded = table.querySelector('.od-stock-more:not([hidden]) > td');
                return expanded.colSpan === cols.length &&
                    Math.abs(cols.at(-1).getBoundingClientRect().right-table.getBoundingClientRect().right)<2 &&
                    [...table.querySelectorAll('.od-stock > td')].every(cell=>cell.scrollWidth<=cell.clientWidth+1);
            }""")
            chosen.click()
            assert chosen.get_attribute("aria-pressed") == "true"
            assert loc(".od-stock-link").first.get_attribute("aria-expanded") == "true"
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
                self.visit("opportunities/explore", "[data-scan-view=hidden]")
                loc("[data-scan-view=hidden]").click()
            loc(retry).wait_for()
            self.failed.remove(name)
            loc(retry).click()
            loc(ready).first.wait_for()
            self.check()
        self.failed.add("screener")
        self.visit("opportunities/explore/new", ".od-stock-link")
        p.reload()
        retry = loc("#scan-results [data-retry-scr]")
        retry.wait_for()
        loc("[data-od-filters]").click()
        loc("[data-scan-field=mode]").select_option("profit")
        assert retry.is_visible() and not loc(".od-blank").count()
        self.failed.remove("screener")
        retry.click()
        loc("#scan-results .od-market-total").wait_for()
        assert loc("[data-scan-field=mode]").input_value() == "profit"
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

    def issuer_and_refresh(self):
        """A legacy queue can acquire an issuer later, including after a failed request."""
        p, loc = self.page, self.page.locator
        review = self.data.get("dailyReview") or {}
        listings = json.loads((self.folder / "hidden.json").read_text(encoding="utf-8"))["rows"]
        refs = [r for b in review.get("bySector", {}).values() for r in b.get("results", [])]
        candidates = {(x["ticker"], x["acc"]) for status in ("queue", "conditional")
                      for x in review.get(status, []) if x["ticker"] not in self.data["stocks"]}
        example = next((x for x in listings if (x.get("t"), x.get("acc")) in candidates and
                        any(r.get("ticker") == x["t"] and r.get("acc") == x["acc"] and
                            r.get("scale", {}).get("end") == x.get("end") for r in refs)), None)
        if not example:
            return
        t = example["t"]
        legacy = {**review, "paused": "최신 SEC 자료 대기"}
        for group in ("queue", "conditional"):
            legacy[group] = [{"ticker": t, "acc": x["acc"]} if x["ticker"] == t else x
                             for x in review.get(group, [])]
        self.override["dashboard"] = {**self.data, "dailyReview": legacy}
        self.failed.add("hidden")
        self.visit("opportunities/review/" + t, "[data-rd=identity]")
        p.wait_for_load_state("networkidle")
        loc("[data-rd=identity]").click()
        self.failed.remove("hidden")
        loc("#rd-retry-id").click()
        loc(f'#rd-note [data-hyp="{t}"]').click()
        assert self.count["ai/" + t] == 0
        assert example["acc"] in loc("#hyp-dialog").inner_text()
        loc("#hyp-dialog [name=idea]").fill("개인 기록 보존 검사")
        when = dt.datetime.fromisoformat(self.data["generated_at"]) + dt.timedelta(minutes=30)
        self.override["dashboard"]["generated_at"] = when.isoformat()
        p.evaluate("window.refresh()")
        loc("#apply-update").wait_for()
        assert loc("#hyp-dialog [name=idea]").input_value() == "개인 기록 보존 검사"
        loc("#hyp-dialog [type=submit]").click()
        entry = p.evaluate("t=>JSON.parse(localStorage.getItem('hypothesis.v1.'+t))[0]", t)
        assert entry["issuer"]["cik"] == example["cik"] and entry["q"] is None
        p.keyboard.press("Escape")
        self.visit("journal", "#journal-items")
        p.reload()
        loc(f'#journal-ticker option[value="{t}"]').wait_for(state="attached")
        assert "개인 기록 보존 검사" in loc("#journal-items").inner_text()
        assert self.count["ai/" + t] == 0
        self.check()

    def saved(self):
        p, loc = self.page, self.page.locator
        self.visit("screener", "[data-scr-save]")
        assert loc("#tabs [aria-current]").text_content() == "기회 발굴"
        assert loc(".od-scope [aria-current]").get_attribute("data-scan-view") == "screener"
        save = loc("[data-scr-save]").first
        symbol = save.get_attribute("data-scr-save")
        save.click()
        assert save.get_attribute("aria-pressed") == "true"
        loc("[data-scan-view=new]").click()
        loc("[data-scan-save]").first.wait_for()
        second = next(b for b in loc("[data-scan-save]").all() if b.get_attribute("data-scan-save") != symbol)
        ticker = second.get_attribute("data-scan-save")
        second.click()
        loc("[data-od-view=saved]").click()
        loc("#saved-companies").wait_for()
        assert loc("[data-unsave]").count() == 2
        p.reload()
        loc(f'[data-unsave="{ticker}"]').click()
        assert p.evaluate("JSON.parse(localStorage['scanSaved.v1'])") == [symbol]
        loc("[data-unsave]").click()
        assert "아직 보관" in loc("#saved-companies").inner_text()
        loc("[data-od-view=explore]").click()
        loc("[data-scan-view=screener]").click()
        save.wait_for()
        assert save.get_attribute("aria-pressed") == "false"
        self.check()

    def weekly(self):
        """Keep private decisions separate from a paused or completed public review."""
        p, loc = self.page, self.page.locator
        stamp = dt.datetime.fromisoformat(self.data["generated_at"]).astimezone(dt.timezone(dt.timedelta(hours=9)))
        today = stamp.date()
        earlier = today - dt.timedelta(days=1)
        review = self.data.get("dailyReview") or {}
        # Only override the state for this isolated test. Do not pretend to approve a public review.
        paused = dict(review, paused="최신 SEC 자료 대기", date=str(earlier))
        self.override["dashboard"] = dict(self.data, dailyReview=paused, discoveries=[])
        self.visit("home", "[data-study-open]")
        loc("[data-study-open]").click()
        assert not loc("[data-study-zero]").count()
        p.keyboard.press("Escape")
        self.override["dashboard"]["dailyReview"] = dict(review, date=str(today), paused=None,
                                                        results=[{"status": "보류"}])
        p.reload()
        loc("[data-study-open]").click()
        loc("[data-study-zero]").click()
        loc("#study-zero textarea").fill("더 관찰할 필요")
        loc("#study-zero [type=submit]").click()
        loc("#study-board").get_by_text("공부 0곳으로 결정", exact=False).wait_for()
        assert "더 관찰할 필요" in loc("#study-board").inner_text()
        p.keyboard.press("Escape")
        assert "공부 0곳으로 기록" in loc("[data-study-summary]").inner_text()
        self.check()

        self.override["dashboard"]["dailyReview"] = paused
        queue = review.get("queue", []) + review.get("conditional", [])
        if not queue:
            return
        p.reload()
        loc("[data-study-open]").wait_for()
        self.visit("opportunities/review", "[data-rd-ticker]")
        ticker = loc("[data-rd-ticker]").first.get_attribute("data-rd-ticker")
        loc("[data-rd-ticker]").first.click()
        loc("#rd-detail [data-study-edit]").wait_for()
        loc("#rd-detail [data-study-edit]").click()
        loc("#study-editor [name=kind]").select_option("study")
        loc("#study-editor [name=reason]").fill("개인 검토 예시 <b>텍스트</b>")
        loc("#study-editor [name=question]").fill("다음 실적에 바뀌는 것은?")
        loc("#study-editor [name=due]").fill(str(today))
        loc("#study-editor [type=submit]").click()
        loc("#study-editor").wait_for(state="hidden")
        assert "내 재점검" in loc("#rd-schedule").inner_text()
        self.visit("journal", "[data-study-open]")
        loc("[data-study-open]").click()
        assert ticker in loc(".study-choice").inner_text()
        assert "<b>텍스트</b>" in loc(".study-choice").inner_text()
        assert not loc("[data-study-zero]").count()
        loc("#study-board [type=search]").fill("다음 실적")
        assert loc(".study-choice").count() == 1
        loc(".study-transfer summary").click()
        with p.expect_download() as download:
            loc("[data-study-export]").click()
        payload = download.value.path().read_bytes()
        events = json.loads(payload)["events"]
        assert [e["kind"] for e in events] == ["none", "study"]
        assert events[-1]["ticker"] == ticker and events[-1]["acc"] in [x["acc"] for x in queue]
        p.keyboard.press("Escape")
        p.evaluate("localStorage.removeItem('weeklyStudy.v1')")
        p.reload()
        loc("[data-study-open]").click()
        loc(".study-transfer summary").click()
        file = dict(name="study.json", mimeType="application/json", buffer=payload)
        loc(".study-transfer input").set_input_files(file)
        loc("[data-study-restore]:enabled").wait_for()
        loc("[data-study-restore]").click()
        loc(".study-transfer [role=status]").filter(has_text="2건 복원").wait_for()
        loc(".study-transfer input").set_input_files(file)
        loc(".study-transfer [role=status]").filter(has_text="추가 0건").wait_for()
        assert loc("[data-study-restore]").is_disabled()
        p.keyboard.press("Escape")
        monday = today + dt.timedelta(days=7 - today.weekday())
        p.clock.set_fixed_time(dt.datetime.combine(monday, dt.time(0, 1), stamp.tzinfo))
        self.visit("home", "[data-study-open]")
        assert "전주까지 누적" in loc(".queue-title").inner_text()
        assert "미결정" in loc("[data-study-summary]").inner_text()
        loc("[data-study-open]").click()
        loc("#study-board select").select_option("due")
        loc("[data-study-again]").click()
        loc("#study-editor [name=kind]").select_option("done")
        loc("#study-editor [name=reason]").fill("재점검 완료")
        loc("#study-editor [name=question]").fill("새 공시 확인")
        loc("#study-editor [type=submit]").click()
        assert not loc(".study-choice").count()
        loc("#study-board select").select_option(str(monday))
        loc("#study-board [type=search]").fill("다음 실적")
        assert "다음 실적" in loc(".study-choice details[open]").inner_text()
        loc("#study-board select").select_option("all")
        loc("#study-board [type=search]").fill("관찰할 필요")
        assert loc(".study-choice").count() == 1
        assert "공부 0곳" in loc(".study-choice").inner_text()
        loc("#study-board [type=search]").fill("")
        assert loc(".study-choice").count() == 3
        assert len(p.evaluate("JSON.parse(localStorage['weeklyStudy.v1'])")) == 3
        self.check()

    def early_research(self, scan):
        p, loc = self.page, self.page.locator
        loc("[data-ig-mode=early]").click()
        seen = [x for x in scan["rows"] if x.get("signal")]
        assert int(loc("[data-ig-mode=early] b").inner_text().replace(",", "")) == len(seen)
        loc("#rb-type").select_option(seen[0]["signal"])
        assert loc("#ig-list [data-ig-company]").count()
        loc("#rb-type").select_option("")
        for proof in ["clear", "new", "pending", "relative", "stable", "unpriced", "below", "unknown", "risk", ""]:
            loc("#rb-proof").select_option(proof)
            if proof in ("unpriced", "below"):
                checked = [r["book"] for r in seen if len(r["book"]["checks"]["clear"]) == 8]
                compare = [b for b in checked if b.get("priceChecks", {}).get("missing") == [] or b.get("clue")]
                count = len(checked)-len(compare) if proof == "unpriced" else sum(not b.get("clue") for b in compare)
                assert loc("#ig-list [data-ig-company]").count() == min(15, count)
            if proof in ("new", "pending", "relative", "stable"):
                expected = sum((len(x["book"]["checks"]["clear"]) == 8 and
                                x["growthPass"] is (False if proof == "new" else None))
                               if proof in ("new", "pending") else
                               (bool(x["book"].get("clue")) if proof == "relative" else x["book"].get("clue") == "stable")
                               for x in seen)
                assert loc("#ig-list [data-ig-company]").count() == min(15, expected)
            self.check()
        if loc("#rb-matches").is_visible():
            loc("#rb-matches").click()
            assert loc("#rb-proof").input_value() == "relative"
            loc("#rb-matches").click()
        loc("[data-rb-open='4']").first.click()
        assert loc("[data-lens='4'][open]").count() == 1
        loc("[data-rb-open='7']").first.click()
        model = loc("[data-rs-model]")
        assert model.get_attribute("open") is not None
        model.locator("[data-rs-mode]").select_option("eps")
        for field, value in [("price", "10"), ("fpe", "20"), ("hurdle", "10")]:
            model.locator(f"[data-rs={field}]").fill(value)
        model.locator("[data-case='1'] [data-rs=per]").fill("20")
        model.locator("[data-case='1'] [data-rs=growth]").fill("10")
        assert "33.1%" in model.locator("[data-rs-result]").inner_text()
        with p.expect_download() as out:
            model.locator("[data-rs-csv] button").click()
        rows = list(csv.reader(io.StringIO(out.value.path().read_text(encoding="utf-8-sig"))))
        assert len(rows) == 4 and all(len(row) == len(rows[0]) for row in rows)
        model.locator("[data-rs=price]").fill("")
        assert model.locator("[data-rs-csv] button").count() == 0
        assert model.locator("[data-rs=price]").get_attribute("aria-invalid") == "true"
        model.locator("[data-rs-mode]").select_option("sales")
        model.locator("[data-rs=price]").fill("10")
        model.locator("[data-rs=ps]").fill("2")
        model.locator("[data-case='1'] [data-rs=margin]").fill("-5")
        assert "이익이 남지 않아" in model.locator(".rs-status").inner_text()
        self.check()
        if scan.get("replay"):
            loc("[data-rb-open=past]").first.click()
            assert loc("#rb-past[open]").count() and "NVDA" in loc("#rb-past").inner_text()
            if capture := scan["replay"].get("coverage"):
                panel = loc("[data-history-capture]")
                panel.locator("summary").click()
                assert panel.locator(".rb-capture>div").count() == 4
                assert "1년 더 관찰" in panel.inner_text()
                with p.expect_download() as saved:
                    panel.locator("button[data-csv]").click()
                rows = list(csv.reader(io.StringIO(saved.value.path().read_text(encoding="utf-8-sig"))))
                assert len(rows) == 13 and all(len(row) == 7 for row in rows)
                assert sum(int(row[5]) for row in rows[1:5]) == sum(x["doubled"] for x in capture["groups"].values())
                self.check()
                panel.locator("summary").click()
            live = loc("[data-live-capture]")
            if live.count():
                live.locator("summary").click()
                first = (self.data.get("industryHistory") or {}).get("firstLook", {})
                if first:
                    with p.expect_download() as saved:
                        live.locator("button[data-csv]").click()
                    rows = list(csv.reader(io.StringIO(saved.value.path().read_text(encoding="utf-8-sig"))))
                    assert len(rows) == len(first)+1 and all(len(r) == 28 for r in rows)
                    for row in rows[1:]:
                        if row[21] > scan["day"]:
                            assert not any(row[22:27]) and row[-1] == "관찰 중"
                else:
                    assert "아직 실제 첫 관찰 기록이 없습니다" in live.inner_text()
                self.check()
                live.locator("summary").click()
            if scan.get("replay", {}).get("rolling"):
                roll = loc("[data-historical-price]")
                roll.locator("summary").click()
                assert "NBIX" in roll.inner_text() and "LFVN" in roll.inner_text()
                with p.expect_download() as saved:
                    roll.locator("button[data-csv]").click()
                data = list(csv.reader(io.StringIO(saved.value.path().read_text(encoding="utf-8-sig"))))
                assert len(data) == len(scan["replay"]["rolling"]["rows"]) + 1
                assert all(len(r) == len(data[0]) for r in data)
                compared = scan["replay"]["rolling"].get("markets")
                if compared:
                    assert "SPY" in roll.inner_text()
                    values = [row[data[0].index("52주 등락(%)")] for row in data[1:]]
                    assert sum(bool(x) for x in values) == sum(compared[k]["known"] for k in ("passing", "other"))
                    assert all(bool(v) != bool(row[-1]) for v, row in zip(values, data[1:]))
                self.check()
                roll.locator("summary").click()
            paths = loc("[data-path-study]").first
            if paths.count():
                assert "-65.5%" in paths.inner_text()
                paths.locator("[data-path-horizon]").select_option("156")
                assert "207.2%" in paths.inner_text()
                paths.locator("[data-path-start]").select_option("6")
                assert paths.locator("[data-path-horizon]").input_value() == "52"
                assert "156주가 지나지" in paths.inner_text()
                paths.locator("[data-path-start]").select_option("2")
                assert "69.2%" in paths.inner_text()
            self.check()
            loc("#rb-past summary").first.click()

    def industry(self):
        """Start with a real scan. Exercise the independent error, CSV and private-note paths."""
        p, loc = self.page, self.page.locator
        g = json.loads((self.folder / "industry-scan.json").read_text(encoding="utf-8"))
        assert g["generated_at"] == self.data["generated_at"]
        if self.data.get("sectorDemand", {}).get("groups"):
            self.visit("opportunities/explore/sectors", ".sd-theme")
            loc(".sd-theme>summary").click()
            if loc(".sd-cloud").count():
                loc(".sd-cloud>summary").click()
                assert "Yahoo Finance" in loc(".sd-cloud").inner_text()
            self.check()
        self.failed.add("industry-scan")
        self.visit("opportunities/explore/value", "#ig .ig-empty button")
        backup = self.data.get("filingBackup", {}).get("watch", {})
        records = self.data.get("filingBackup", {}).get("index", {}).get("records", {})
        filings = {t: r for t, r in records.items() if "new" in r}
        if filings:
            assert loc(".fb-board[open] .fb-links a").count() == len(filings)
            for t, record in filings.items():
                href = loc(".fb-links a").filter(has_text=re.compile(rf"^{re.escape(t)} ")).get_attribute("href")
                assert href.endswith(record["new"]["acc"] + "-index.html")
                assert href.startswith(f'https://www.sec.gov/Archives/edgar/data/{record["cik"]}/')
        if backup:
            assert loc(".fb-board[open] .fb-pairs details").count() == len(backup)
            first = loc(".fb-pairs details").first
            first.locator("summary").click()
            assert "Yahoo Finance" in first.inner_text()
            self.check()
        self.failed.clear()
        self.override["industry-scan"] = dict(g, generated_at="old")
        loc("#ig .ig-empty button").click()
        p.wait_for_function("document.querySelector('#ig .ig-empty button') !== null")
        assert loc("#ig-title").count() == 0
        self.override.clear()
        loc("#ig .ig-empty button").click()
        if not g["rows"]:
            loc("#ig .ig-empty").wait_for()
            return
        loc("#ig-scope").wait_for()
        if backup:
            loc(".fb-board>summary").click()
            assert loc(".fb-pairs details").count() == len(backup)
            assert loc(".fb-links a").count() == sum(
                1 for r in g["rows"] if r["t"] in filings and filings[r["t"]]["cik"] == r["cik"]
                and filings[r["t"]]["anchor"] == r["acc"])
            self.check()
            loc(".fb-board>summary").click()
        assert loc("[data-ig-mode=both] b").inner_text().replace(",", "") == str(g["stats"]["both"])
        loc("[data-ig-mode=all]").click()
        if len(g["rows"]) > 15:
            loc("[data-ig-more]").click()
            assert loc("[data-ig-company]").count() == min(30, len(g["rows"]))
        if g["stats"].get("emerging"):
            self.early_research(g)
            self.visit("opportunities/review", ".od-research")
            loc(".od-research").click()
            loc(".ig-overview[open]").wait_for()
            forecasts = [r for r in g["rows"] if r.get("execution")]
            if forecasts:
                loc("#mr-board>summary").click()
                assert loc("#mr-board tbody tr").count() == len(forecasts)
                with p.expect_download() as file:
                    loc("[data-csv=management-guidance]").click()
                lines = list(csv.reader(io.StringIO(file.value.path().read_text(encoding="utf-8-sig"))))
                assert all(len(line) == len(lines[0]) for line in lines)
                assert sum(line[-1] == "포함" for line in lines[1:]) == sum(
                    section["n"] for company in forecasts for section in company["execution"].values())
                for category, key in [("cut","cuts"), ("miss","below"), ("missing","missing")]:
                    relevant = [r for r in forecasts if any(x.get(key) for x in r["execution"].values())]
                    if relevant:
                        loc("#mr-filter").select_option(category)
                        assert loc("#mr-results tbody tr").count() == len(relevant)
                        with p.expect_download() as file:
                            loc("[data-csv=management-guidance]").click()
                        rows = list(csv.reader(io.StringIO(file.value.path().read_text(encoding="utf-8-sig"))))
                        assert {x[0] for x in rows[1:]} == {r["t"] for r in relevant}
                loc("#mr-filter").select_option("all")
                self.check()
                revised = next((r for r in forecasts if any(x.get("revisions") for x in r.get("outlooks", []))), None)
                if revised:
                    loc(f'#mr-board a[href$="/{revised["t"]}/execution"]').click()
                    loc("[data-lens='5'][open]").wait_for()
                    assert revised["t"] in loc("#ig-title").inner_text()
                    loc(".mr-revisions summary").first.click()
                    loc(".mr-details summary").first.click()
                    assert loc(".mr-history tbody a").first.is_visible()
                    self.check()
                    self.visit("opportunities/explore/value/view/brief", ".ig-overview[open]")
            if g.get("demand", {}).get("groups"):
                loc("#ig-demand>summary").click()
                if loc(".sd-study").count():
                    loc(".sd-study summary").click()
                    with p.expect_download() as file:
                        loc("[data-csv=contract-growth]").click()
                    lines = list(csv.reader(io.StringIO(file.value.path().read_text(encoding="utf-8-sig"))))
                    assert all(len(line) == len(lines[0]) for line in lines)
                    assert sum(bool(x[-1]) for x in lines[1:]) == sum(x["n"] for x in g["demand"]["contracts"])
                    peers = g["demand"].get("contractPeers", {})
                    if peers.get("pairs"):
                        with p.expect_download() as file:
                            loc("[data-csv=contract-pairs]").click()
                        lines = list(csv.reader(io.StringIO(file.value.path().read_text(encoding="utf-8-sig"))))
                        assert len(lines) == len(peers["pairs"]) + 1
                        assert all(len(line) == 17 for line in lines)
                        assert sum(bool(x[-1]) for x in lines[1:]) == peers["n"]
                if loc("#ig-demand-history").count():
                    loc("#ig-demand-history>summary").click()
                self.check()
                loc("[data-ig-sector]").first.click()
                assert loc("[data-ig-mode=demand]").get_attribute("aria-pressed") == "true"
                assert loc("#ig-scope").input_value()
                self.check()
            reports = [r for r in g["rows"] if r.get("book", {}).get("evidence")]
            assert loc('.ig-overview nav[aria-label="기업별 분석 보고서"] a').count() == len(reports)
            self.check()
            if reports:
                ticker = reports[0]["t"]
                loc(f'.ig-overview a[href$="/{ticker}"]').click()
                loc(f'#ig-title:has-text("{ticker}")').wait_for()
                assert loc("[data-rb-report]").is_visible()
                self.check()
            direct = next((r for r in g["rows"] if r["t"] == "IREN"), g["rows"][0])
            self.visit("opportunities/explore/value/" + direct["t"], "[data-ig-top]")
            assert direct["t"] in loc("#ig-title").inner_text()
            if backup.get(direct["t"], {}).get("cik") == direct["cik"]:
                loc(".fb-compare>summary").click()
                assert "Yahoo Finance" in loc(".fb-compare").inner_text()
                self.check()
            if p.viewport_size["width"] <= 820:
                assert loc("#ig-title").evaluate("e=>e.getBoundingClientRect().top < innerHeight")
            if direct.get("book", {}).get("shares"):
                loc('[data-lens="6"] summary').first.click()
                assert "순변화" in loc('[data-lens="6"]').inner_text()
            loc("[data-ig-top]").click()
            assert loc("#ig-scope").evaluate("e=>e===document.activeElement")
            self.visit("opportunities/explore/value/view/relative", "#rb-proof")
            assert loc("#rb-proof").input_value() == "relative"
            if g.get("replay"):
                self.visit("opportunities/explore/value/view/past", "#rb-past[open]")
                assert loc("#rb-past").get_attribute("open") is not None
            self.visit("opportunities/explore/value/view/early", "#rb-proof")
            assert loc("#rb-proof").input_value() == ""
        for mode in ["growth", "sales", "priced", "both", "all"]:
            loc(f"[data-ig-mode={mode}]").click()
            self.check()
        if loc("#ig-tools").is_visible():
            loc("#ig-tools").click()
        loc("#ig-sort").select_option("discount")
        loc("#ig-scope").select_option(index=1)
        loc("#ig-query").fill("____NO_COMPANY____")
        loc("#ig-list .ig-empty").wait_for()
        loc("#ig-list [data-ig-reset]").click()
        sample = next((r for r in g["rows"] if "median" in r["value"] and r["t"] not in self.data["stocks"]),
                      g["rows"][0])
        t = sample["t"]
        loc("#ig-query").fill(t)
        loc(f'[data-ig-company="{t}"]').click()
        assert t in loc("#ig-title").inner_text()
        for item in loc("#ig-report summary").all():
            item.click()
            self.check()
        if "median" in sample["value"]:
            loc("[data-ig-eps]").fill("10")
            assert "33.1%" in loc("[data-ig-output]").inner_text()
            loc("[data-ig-per]").select_option(index=1)
            loc("[data-ig-eps]").fill("")
            assert "정수" in loc("[data-ig-output]").inner_text()
        with p.expect_download() as file:
            loc("#ig-export button").click()
        table = list(csv.reader(io.StringIO(file.value.path().read_text(encoding="utf-8-sig"))))
        assert any(r[3] == t for r in table[1:])
        assert all(len(r) == len(table[0]) for r in table)
        loc("[data-ig-save]").click()
        assert loc("[data-ig-save]").get_attribute("aria-pressed") == "true"
        assert t in p.evaluate("JSON.parse(localStorage.getItem('scanSaved.v1'))")
        form = loc(".ig-note")
        if form.count():
            form.locator("[name=idea]").fill("테스트 가설")
            form.locator("[name=evidence]").fill("보상 기준 확인 <img src=x>")
            form.locator("[name=due]").fill(g["day"])
            form.locator("button").click()
            assert "추가했습니다" in form.locator("[role=status]").inner_text()
            loc("[data-rb-open='7']").click()
            loc("[data-rs=hurdle]").fill("17.31")
            with p.expect_download() as export:
                loc("[data-rb-report]").click()
            report = export.value.path().read_text(encoding="utf-8")
            assert report.count("<h2>") == 7 and "17.31" in report and t in report
            assert export.value.suggested_filename == f"research-{t}-{g['day']}.html"
            for word in ("테스트 가설", "<img", "<script", "<input", "localStorage", "보관 해제", "undefined", "NaN"):
                assert word not in report, word
            rec = p.evaluate("t=>JSON.parse(localStorage.getItem('hypothesis.v1.'+t))[0]", t)
            assert rec["issuer"]["cik"] == sample["cik"] and rec["issuer"]["acc"] == sample["acc"]
            assert rec["q"]["cash"] is None and rec["q"]["shares"] is None
            assert "보상 기준 확인" in rec["note"]
            self.visit("journal", ".journal-entry")
            assert "보상 기준 확인" in loc("#journal-items").inner_text()
            assert not loc("#journal-items img").count()
        self.visit("opportunities/saved", "[data-unsave]")
        loc(f'#saved-companies a[href="#opportunities/explore/value/{t}"]').click()
        loc("#ig-title").wait_for()
        assert t in loc("#ig-title").inner_text()
        self.check()
        self.visit("opportunities/explore", '#sector-content a[href*="/value/theme/"]')
        loc('#sector-content a[href*="/value/theme/"]').click()
        loc("#ig-scope").wait_for()
        assert loc("#ig-scope").input_value().startswith("theme:")
        self.check()


    def empty_watchlist(self):
        self.override["dashboard"] = {**self.data, "stocks": {}}
        self.visit("stocks", "[data-retry-dashboard]")
        self.override["dashboard"]["watchlist"] = {"us": [], "kr": []}
        self.page.locator("[data-retry-dashboard]").click()
        self.page.locator("#watch-add").wait_for()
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
            market = Snapshot(browser,args.data,width)
            market.market_discovery()
            market.page.context.close()
            by_business = Snapshot(browser, args.data, width)
            by_business.business_discovery()
            by_business.page.context.close()
            home = Snapshot(browser, args.data, width)
            home.overview()
            home.saved()
            home.page.context.close()
            if (args.data / "industry-scan.json").is_file():
                scan = Snapshot(browser, args.data, width)
                scan.industry()
                scan.page.context.close()
            smoke = Snapshot(browser, args.data, width)
            smoke.markets()
            smoke.calendar()
            smoke.screener()
            smoke.stocks()
            smoke.dialogs(args.ticker)
            smoke.review()
            smoke.peers()
            smoke.search()
            smoke.page.context.close()
            if smoke.data.get("watchResearch"):
                watch = Snapshot(browser, args.data, width)
                watch.watch_research(args.ticker)
                watch.page.context.close()
            recovery = Snapshot(browser, args.data, width)
            recovery.recovery(args.ticker)
            recovery.page.context.close()
            issuer = Snapshot(browser, args.data, width)
            issuer.issuer_and_refresh()
            issuer.page.context.close()
            choices = Snapshot(browser, args.data, width)
            choices.weekly()
            choices.page.context.close()
            empty = Snapshot(browser, args.data, width)
            empty.empty_watchlist()
            empty.page.context.close()
            print(f"{width}px · 전체 탭, {len(smoke.data['stocks'])}종목, 개인 기록과 주간 결정, 탐색, 복구 통과", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
