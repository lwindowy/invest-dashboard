"""Optional offline axe-core checks using the same Pages snapshot as browser_smoke.py."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from browser_smoke import SITE, Snapshot


def audit(snapshot, axe, ticker, theme):
    page = snapshot.page
    loc = page.locator
    snapshot.visit("home", "#week-hyp")
    page.add_script_tag(path=axe)
    cases = 0
    failures = []

    def check(name, selector="html"):
        nonlocal cases
        cases += 1
        snapshot.check()
        violations = loc(selector).evaluate("""async el => {
          const result = await axe.run(el === document.documentElement ? document : el, {
            runOnly: {type:'tag', values:['wcag2a','wcag2aa','wcag21a','wcag21aa']},
            resultTypes:['violations'], iframes:false
          });
          return result.violations.map(v => [v.id, v.nodes.length, v.nodes[0].target]);
        }""")
        if violations:
            failures.append((name, violations))

    def style(key, value):
        if loc("html").get_attribute("data-" + key) != value:
            if key == "color":
                loc("#btn-settings").click()
            loc("#btn-" + key).click()
            if key == "color":
                page.keyboard.press("Escape")
        assert loc("html").get_attribute("data-" + key) == value

    def dialog(name, opener, ready="dialog[open]"):
        loc(opener).first.click()
        loc(ready).wait_for()
        check(name, "dialog[open]")
        page.keyboard.press("Escape")
        loc("dialog[open]").wait_for(state="hidden")

    style("theme", theme)
    check("home")
    if loc(".week-study summary").count():
        loc(".week-study summary").click()
        check("weekly study")
        loc(".week-study summary").click()
    dialog("private weekly choices", "[data-study-open]")
    dialog("settings", "#btn-settings")
    dialog("sync", "#sync-summary")
    if loc("#btn-menu").is_visible():
        loc("#btn-menu").click()
        check("menu")
        page.keyboard.press("Escape")
    routes = [
        ("market", "[data-help]"), ("market/macro", "[data-chart]"),
        ("market/flows", "#view .card"), ("calendar", "[data-month]"),
        ("opportunities/explore/screener", "[data-sp]"), ("opportunities/saved", "#saved-companies"), ("opportunities", "#review-desk"),
        ("opportunities/explore", "[data-scan-view=new]"),
        ("opportunities/explore/new", "[data-scan-save]"),
        ("opportunities/explore/hidden", "[data-discover-save]"),
        ("opportunities/explore/old", "#opportunities"),
        ("opportunities/history", "#od-history"),
        ("stocks", "#watch-add"), ("journal", "#journal-items"),
    ]
    if (snapshot.folder / "industry-scan.json").is_file():
        routes.append(("opportunities/explore/value", "#ig-scope"))
    study = "opportunities/history/market"
    business = "opportunities/review/market"
    has_lines = snapshot.data.get("marketResearch", {}).get("business")
    desk = business + ("/sic" if has_lines else "")
    routes.extend([(study+"/business","[data-bh-summary]"),(study+"/business/records","[data-bh-records]"),
                   (study+"/business/follow","[data-bh-follow]")])
    routes.extend([(study,"#mk [data-m-stats] h3"),(study+"/records","[data-m-record]"),
                   (study+"/vintage","#mk [data-m-horizon='60']"), (study+"/vintage-records","[data-m-record]"),
                   (study+"/portfolio","[data-m-account]"),(study+"/follow","[data-m-track]")])
    if snapshot.data.get("marketResearch",{}).get("digest"):
        routes.append((desk,"[data-m-field=query]"))
        if has_lines:
            routes.append((business,"[data-bs-field=query]"))
    if snapshot.data.get("sectorDemand", {}).get("groups"):
        routes.append(("opportunities/explore/sectors", "#sector-content"))
    kr = snapshot.data["watchlist"]["kr"]
    if kr:
        routes.append(("stocks/" + kr[0]["ticker"], "#calc p"))
    if ticker in (snapshot.data.get("watchResearch") or {}).get("items", {}):
        routes.append(("stocks/" + ticker + "/research", "#wr-note[open]"))
    routes.append(("stocks/" + ticker, "#calcout"))
    for route, ready in routes:
        snapshot.visit(route, ready)
        check(route)
        if route in (study,study+"/records",study+"/vintage",study+"/vintage-records"):
            loc(".mk-case summary").first.click()
            loc("#mk .mk-sheet").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
            if loc("[data-m-transitions]").count():
                loc("[data-m-transition]").wait_for()
            check("market research expanded "+route)
            if route in (study,study+"/vintage"):
                loc('[data-m-cohort]').select_option("room")
                check("sustained growth historical outcomes")
        elif route == study+"/portfolio":
            loc("[data-m-account]").select_option("union")
            loc("[data-m-assume]").select_option("loss")
            loc("#mk details").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
            check("market portfolio and constituents")
        elif route == study+"/follow" and loc(".mk-initial").count():
            loc(".mk-initial summary").click()
            loc("[data-initial-term]").select_option("36")
            loc("[data-initial-scope]").select_option("miss")
            check("first observation for every issuer")
        elif route == study+"/business/records":
            loc('[data-bh-audit] summary').click()
            check("first comparison by industry")
            loc('[data-bh-origin=miss][data-sector=""]').click()
            loc('.bs-h-record summary').first.click()
            check("business selection audit")
        elif route == business and has_lines:
            loc('.bs-dist summary').click()
            check("sector representation")
            loc('[data-bs-sector]').first.click()
            if loc('.bs-why summary').count():
                loc('.bs-why summary').click()
                check("sector filtering reasons")
            loc('[data-bs-reset]').click()
            loc('[data-bs-field=query]').fill('Q99Z')
            check("business filters with no results")
            loc('[data-bs-reset]').click()
            loc('[data-bs-scope=all]').click()
            loc('[data-bs-company]').first.click()
            loc('[data-bs-checks]').wait_for()
            loc("#mk details").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
            check("business selection rationale and disclosures")
        elif route == desk:
            loc('[data-m-mode=all]').click()
            loc('[data-m-field=type]').select_option('union')
            check("combined market results")
            loc('[data-m-mode=early]').click()
            loc('[data-m-losses]').click()
            loc('[data-m-field=type]').select_option("belowSales")
            check("operating funding and sales multiples")
            loc('[data-m-mode=picks]').click()
            if loc(".mk-demand").count():
                loc(".mk-demand summary").click()
                check("buyer industry signals")
                loc(".mk-demand summary").click()
            loc('.mk-distribution summary').click()
            check("industry coverage")
            loc('.mk-distribution summary').click()
            loc('[data-m-mode=room]').click()
            loc('[data-m-field=type]').select_option("operatingLoss")
            check("newly profitable and loss making companies")
            if loc('[data-m-ticker]').count():
                loc('[data-m-ticker]').first.click()
                loc('[data-m-save]').wait_for()
                loc('#mk .mk-sheet').evaluate_all("xs=>xs.forEach(x=>x.open=true)")
                check("newly profitable and loss making details")
                loc('.mk-back a[href="#'+desk+'"]').click()
                loc('[data-m-mode=picks]').wait_for()
            loc('[data-m-mode=picks]').click()
            if not loc('[data-m-ticker]').count():
                loc('[data-m-mode=all]').click()
            loc('[data-m-ticker]').first.click()
            loc('[data-m-save]').wait_for()
            loc("#mk .mk-sheet").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
            check("market candidate detail")
        elif route == "stocks":
            if loc("#wr-queue summary").count():
                loc("#wr-queue summary").click()
                check("watch research queue")
                loc("#wr-queue summary").click()
            loc("#watch-add").click()
            check("add stock")
            loc("#watch-add").click()
            if loc("#watch-metrics").is_visible():
                loc("#watch-metrics").click()
                check("watch metrics")
            loc("[data-act=edit]").click()
            check("edit stocks")
        elif route.endswith("/research"):
            loc("#wr-note details").evaluate_all("els=>els.forEach(e=>e.open=true)")
            check("company report, controls, evidence and revision history", "#wr-note")
        elif route == "market/macro":
            dialog("help", "[data-help]")
            dialog("chart", "[data-chart]", "#chart-plot svg")
            for summary in loc(".expectations summary").all():
                summary.click()
            check("rate details")
        elif route == "market/flows":
            for summary in loc(".series-notes summary").all():
                summary.click()
            check("indicator notes")
        elif route == "opportunities/explore/sectors" and loc(".sd-theme").count():
            loc(".sd-theme, .sd-theme details").evaluate_all("els=>els.forEach(e=>e.open=true)")
            check("industry indicators and customer capex")
        elif route == "opportunities/explore/value":
            if loc("#ig-tools").is_visible():
                loc("#ig-tools").click()
            loc("[data-ig-mode=all]").click()
            for summary in loc("#ig summary").all():
                summary.click()
            check("industry screen and issuer evidence")
            if loc("[data-ig-mode=early]").count():
                loc("[data-ig-mode=early]").click()
                if loc("#rb-matches").is_visible():
                    loc("#rb-matches").click()
                    loc("#ig-report details").evaluate_all("els=>els.forEach(e=>e.open=true)")
                    check("emerging business and valuation")
                scan = json.loads((snapshot.folder / "industry-scan.json").read_text(encoding="utf-8"))
                if loc("#ig-demand").count():
                    loc("#ig-demand, #ig-demand details").evaluate_all("els=>els.forEach(e=>e.open=true)")
                    check("industry demand comparison")
                if any(r.get("outlooks") for r in scan["rows"]):
                    t = next(r["t"] for r in scan["rows"] if r.get("outlooks"))
                    snapshot.visit(route + "/" + t, "#ig-title")
                    loc("#ig-report details").evaluate_all("els=>els.forEach(e=>e.open=true)")
                    check("revenue guidance history")
                with_revisions = [r["t"] for r in scan["rows"] if
                                  any(x.get("revisions") for x in r.get("annualOutlooks", []))]
                if with_revisions:
                    snapshot.visit(route + "/" + with_revisions[0] + "/execution", "[data-lens='5'][open]")
                    loc("[data-lens='5'] details").evaluate_all("els=>els.forEach(e=>e.open=true)")
                    check("annual guidance revisions")
                if any(r["t"] == "IREN" for r in scan["rows"]):
                    snapshot.visit(route + "/IREN", "#ig-title")
                    page.wait_for_function("document.querySelector('#ig-title').textContent.includes('IREN')")
                    loc("#ig-report details").evaluate_all("els=>els.forEach(e=>e.open=true)")
                    check("capacity and financing")
                    if loc("#rb-past").count():
                        loc("#rb-past, #rb-past details").evaluate_all("els=>els.forEach(e=>e.open=true)")
                        check("historical scope and comparisons")
        elif route == "opportunities/explore/screener":
            loc("#scr-advanced>summary").click()
            loc(".discover-help summary").click()
            loc("[data-sp='1']").click()
            loc("[data-sf-add]").click()
            check("screener filters")
            loc("[data-clear-screen]").first.click()
            if loc("[data-scr-more]").first.is_visible():
                loc("[data-scr-more]").first.click()
                check("screener metrics")
        elif route == "calendar":
            dialog("milestone", '[data-milestone=""]')
            loc("#cal-filter").click()
            if loc("[data-cal-day]").count():
                loc("[data-cal-day]").first.click()
            check("month choices")
            loc("[data-ct-mode=past]").click()
            check("earnings events")
        elif route == "opportunities":
            dialog("filters", "#rd-filter")
            dialog("review criteria", "[data-rd=criteria]")
            loc("#od-tools").click()
            check("stock tools", "#od-picker")
            loc("#pick45").select_option(ticker)
            loc('[data-scenario45=""]').click()
            loc("[data-record45]").wait_for()
            check("scenario", "dialog[open]:not(#od-picker)")
            page.keyboard.press("Escape")
            page.keyboard.press("Escape")
            if loc("[data-rd-ticker]").count():
                loc("[data-rd-ticker]").first.click()
                loc("[data-rd=evidence]").wait_for()
                check("company")
                if loc("[data-study-edit]").count():
                    dialog("study decision", "[data-study-edit]")
                if loc(".od-receipt summary").count():
                    loc(".od-receipt summary").click()
                    check("original disclosure")
                    loc(".od-receipt summary").click()
                if loc(".od-industry-question").count():
                    loc(".od-industry-question summary").click()
                    check("related industry")
                loc("[data-rd=evidence]").click()
                loc("#rd-body").wait_for()
                check("evidence", "dialog[open]")
                for item in loc("#rd-body .rd-sample").all():
                    item.locator(":scope > summary").first.click()
                check("price comparisons", "dialog[open]")
                page.keyboard.press("Escape")
                loc("dialog[open]").wait_for(state="hidden")
                if loc(".od-bar").count():
                    dialog("sales", ".od-bar")
        elif route == "opportunities/explore/old":
            for summary in loc(".peer-fold>summary").all():
                summary.click()
            if loc(".peer-row").count():
                loc(".peer-row>summary").first.click()
                for summary in loc(".peer-row[open] .op-item summary").all():
                    summary.click()
            check("peer analysis")
        elif route in ("opportunities/explore/new", "opportunities/explore/hidden"):
            loc("[data-od-filters]").click()
            check(route + " filters", "#scan-panel")
            loc("[data-od-filters]").click()
            loc(".od-stock-link").first.click()
            check(route + " detail", "#scan-panel")
        elif route == "stocks/" + ticker:
            for name in ("research", "business", "payoff", "hyp"):
                dialog(name, f'[data-{name}="{ticker}"]')

    snapshot.visit("market/industry", ".sm-map")
    check("industry")
    for mode in ["light", "dark"]:
        style("theme", mode)
        for color in ["kr", "us"]:
            style("color", color)
            for period in ["d1", "w1", "m1", "ytd"]:
                loc(f"[data-map-p={period}]").click()
                check(f"map {mode} {color} {period}", "#smap")
    assert not failures, failures
    print(f"{page.viewport_size['width']}px · axe-core {page.evaluate('axe.version')} · {cases}개 조합 통과",
          flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=SITE / "data")
    parser.add_argument("--axe", type=Path, required=True, help="Path to a local copy of axe.min.js")
    parser.add_argument("--chromium", help="Chromium executable (default: Playwright's browser)")
    parser.add_argument("--ticker", default="NVDA", help="US watchlist company with positive FCF")
    args = parser.parse_args()
    if not __debug__ or not args.axe.is_file():
        parser.error("Enable Python assertions and provide a local axe.min.js file.")
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=args.chromium)
        for width, theme in [(1280, "light"), (390, "dark")]:
            snapshot = Snapshot(browser, args.data, width)
            audit(snapshot, args.axe, args.ticker, theme)
            snapshot.page.context.close()
        browser.close()


if __name__ == "__main__":
    main()
