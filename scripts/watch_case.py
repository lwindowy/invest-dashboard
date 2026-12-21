"""Company-specific context and review questions. Source facts and interpretations are kept separate."""

import datetime as dt
import re
from urllib.parse import urlsplit

import management_review
import watch_outlooks
from review_prices import finite
from watch_numbers import compact
from watch_sources import ACC, REPORTS, timestamp, valid_date

FORM_IMPACT = {
    "1.01": ("주요 계약", "상대방·금액·취소 조항과 매출로 잡히는 시점을 확인하세요."),
    "1.02": ("계약 종료", "취소된 잔액과 대체 주문을 확인하세요."),
    "1.03": ("파산·법정관리", "기존 주주의 권리와 구조조정 절차를 확인하세요."),
    "2.01": ("인수·매각", "인수 효과를 뺀 기존 사업 성장률과 인수 대가를 분리하세요."),
    "2.03": ("채무 발생", "만기·금리·담보와 투자 일정이 맞는지 확인하세요."),
    "2.05": ("구조조정", "일회성 비용과 절감 목표를 나눠 확인하세요."),
    "2.06": ("자산 손상", "손상 사유와 장부가치 재산정 근거를 확인하세요."),
    "3.01": ("상장유지 통지", "개선 기한과 상장 요건을 확인하세요."),
    "3.02": ("미등록 증권 판매", "전환 조건·발행가와 희석 가능 주식 수를 확인하세요."),
    "4.01": ("감사인 변경", "이전 감사인과의 의견 불일치 여부를 확인하세요."),
    "4.02": ("재무제표 신뢰 철회", "영향받은 기간과 정정 공시를 확인할 때까지 판단을 보류하세요."),
    "5.02": ("임원·이사 또는 보상 변경", "퇴임·선임·보상 중 어느 항목인지 원문에서 확인하세요."),
}
OTHER_FORMS = {
    "S-3": "증권 발행 등록",
    "F-3": "증권 발행 등록",
    "S-3ASR": "증권 발행 등록",
    "F-3ASR": "증권 발행 등록",
    "424B5": "투자설명서",
    "424B3": "투자설명서",
    "S-1": "증권 등록",
    "F-1": "증권 등록",
    "NT 10-K": "연간보고 지연",
    "NT 10-Q": "분기보고 지연",
    "25": "상장 폐지 관련",
    "25-NSE": "상장 폐지 관련",
}


def issuer_url(url, cik):
    if not isinstance(url, str) or len(url) > 600:
        return False
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            return False
    except ValueError:
        return False
    if (parsed.hostname == "sec.gov" or parsed.hostname.endswith(".sec.gov")) and cik:
        match = re.search(r"/edgar/data/(\d+)/", parsed.path, re.IGNORECASE)
        if match and int(match[1]) != cik:
            return False
    return True


def attributed(field, sources, cik, today):
    for idx in (field or {}).get("src", []):
        if type(idx) is not int or not 1 <= idx <= len(sources):
            continue
        source = sources[idx - 1] or {}
        url = source.get("url")
        day = source.get("date")
        if not issuer_url(url, cik) or (day and not valid_date(day, today, 3650)):
            continue
        return compact(dict(url=url, date=day or None))


def identity(item, stock, docs, today):
    t, cik = item["ticker"], item.get("cik")
    feed = item.get("feed") or {}
    fund = stock.get("fund") or {}
    result = compact(
        dict(
            name=feed.get("issuer") or fund.get("long_name"),
            industry=fund.get("industry") or feed.get("industry"),
            sic=feed.get("sic"),
        )
    )
    people = []
    if item.get("conflict"):
        return {}, []
    p = stock.get("profile") or {}
    checked = max(p.get("checked", ""), p.get("updated", ""))
    latest = max((x["date"] for x in docs if x["form"].removesuffix("/A") in REPORTS), default="")
    if p.get("ticker") == t and valid_date(checked, today, 365):
        for key, field in (("one_liner", "business"), ("strengths", "edge"), ("risks", "risk")):
            statements = [p.get(key)] if key == "one_liner" else p.get(key, [])
            for entry in statements:
                ref = attributed(entry, p.get("sources", []), cik, today)
                if ref and entry.get("text"):
                    result[field] = dict(ref, text=entry["text"][:300])
                    break
        if result.get("business"):
            result.update(
                checked=checked, outdated=bool(latest > checked or not valid_date(checked, today, 180))
            )
        for person in p.get("management", [])[:5]:
            ref = attributed(person, p.get("sources", []), cik, today)
            if ref and person.get("name") and person.get("role"):
                people.append(dict(ref, name=person["name"], role=person["role"], asof=checked))
    # A failed worker delivery must not erase a previously sourced introduction.
    # seed() already discards any prior report on a registration/issuer change.
    previous = item.get("report") or {}
    saved = previous.get("identity") or {}
    date = saved.get("checked")
    if not p and valid_date(date, today, 365) and (cik or item.get("market") == "kr"):
        for key in ("business", "edge", "risk"):
            field = saved.get(key) or {}
            if (
                field.get("text")
                and issuer_url(field.get("url"), cik)
                and (not field.get("date") or valid_date(field["date"], today, 3650))
            ):
                result[key] = dict(field)
        if result.get("business"):
            result.update(
                checked=date,
                retained=True,
                outdated=bool(saved.get("outdated") or latest > date or not valid_date(date, today, 180)),
            )
            people = [
                dict(x)
                for x in (previous.get("leadership") or {}).get("people", [])[:5]
                if x.get("asof") == date and issuer_url(x.get("url"), cik) and x.get("name") and x.get("role")
            ]
    if not people and valid_date(fund.get("fetched"), today, 30):
        for officer in fund.get("officers", [])[:5]:
            if officer.get("name") and officer.get("role"):
                people.append(
                    dict(
                        name=officer["name"],
                        role=officer["role"],
                        asof=fund["fetched"],
                        url=f"https://finance.yahoo.com/quote/{t}/profile/",
                    )
                )
    return result, people


def events(docs, today):
    result = []
    for doc in docs:
        if not valid_date(doc["date"], today, 120):
            continue
        checks = [FORM_IMPACT[code] for code in doc["codes"] if code in FORM_IMPACT]
        form = doc["form"].removesuffix("/A")
        if form in OTHER_FORMS:
            message = (
                "상장 규정과 시한, 후속 공시를 확인하세요."
                if form.startswith(("25", "NT "))
                else "등록만으로 주식 수가 늘지는 않습니다. 신주 발행과 구주 매출을 구분하세요."
            )
            checks.append((OTHER_FORMS[form], message))
        if checks:
            result.append(
                dict(
                    acc=doc["acc"],
                    date=doc["date"],
                    url=doc["url"],
                    form=doc["form"],
                    labels=[x[0] for x in checks],
                    checks=[x[1] for x in checks],
                )
            )
    return result


def evidence_link(cik, acc):
    if cik and ACC.fullmatch(str(acc)):
        return f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.html"


def leadership(item, data, row, people, docs, today):
    t, cik = item["ticker"], item.get("cik")
    if item.get("conflict"):
        return {}
    team = row.get("management") or {}
    if (
        team.get("people")
        and valid_date(team.get("peopleDate"), today, 365)
        and (not people or team["peopleDate"] > people[0]["asof"])
    ):
        people = [dict(p, asof=team["peopleDate"]) for p in team["people"][:5] if issuer_url(p.get("url"), cik)]
    result = dict(people=people, events=events(docs, today))
    edgar = data.get("sec") or {}
    firm = (edgar.get("companies") or {}).get(t) or {}
    if (
        cik
        and firm.get("cik") == cik
        and not firm.get("form4_amended")
        and valid_date(edgar.get("fetched"), today, 30)
    ):
        trades = [
            x
            for x in firm.get("insider", [])
            if valid_date(x.get("date"), today, 90)
            and valid_date(x.get("filed"), today, 90)
            and x["date"] <= x["filed"]
            and x.get("code") in ("P", "S")
        ]
        if trades:
            result["insider"] = dict(
                fetched=edgar["fetched"],
                buy=sum(x["code"] == "P" for x in trades),
                sell=sum(x["code"] == "S" for x in trades),
                plan=sum(x["code"] == "S" and x.get("planned") is True for x in trades),
                last=max(x["filed"] for x in trades),
            )
    book = row.get("book") or {}
    pay = book.get("pay") or {}
    if (
        valid_date(pay.get("filed"), today, 540)
        and finite(pay.get("total"))
        and pay["total"] >= 0
        and evidence_link(cik, pay.get("acc"))
    ):
        result["pay"] = dict(pay, url=evidence_link(cik, pay["acc"]))
    if people and any("5.02" in d["codes"] and d["date"] > people[0]["asof"] for d in docs):
        result["verifyPeople"] = True
    previous = (item.get("report") or {}).get("leadership") or {}
    prior = previous.get("people") or []
    if people and prior and previous.get("verifyPeople") and people[0]["asof"] <= prior[0]["asof"]:
        result["verifyPeople"] = True
    return result


def track(item, row, picture, operations, data, today):
    """Use the existing dated history for unscanned issuers too. Mirror actuals are tagged."""
    cik = item.get("cik")
    if (
        not cik
        or item.get("conflict")
        or picture.get("blocked")
        or picture.get("mismatch")
        or not picture.get("quarters")
        or picture.get("currency") != "USD"
    ):
        return {}
    t = item["ticker"]
    latest = picture["quarters"][-1]
    receipt = picture.get("document") or {}
    line = dict(t=t, cik=cik, end=latest["end"], sales=latest["revenue"], acc=receipt.get("acc"))
    if row.get("end") == line["end"] and row.get("acc"):
        if line["acc"] and row["acc"] != line["acc"]:
            return {}
        line["acc"] = row["acc"]
    company = dict(
        cik=cik,
        currency=picture["currency"],
        quarterly=picture["quarters"] if picture["kind"] in ("sec", "public") else [],
        annual=picture["years"] if picture.get("yearKind", picture["kind"]) in ("sec", "public") else [],
    )
    output = {}
    for kind, field in (("quarter", "outlooks"), ("year", "annualOutlooks")):
        periods = {}
        observed = watch_outlooks.observed(item, kind, today, company, periods)
        candidates = row.get(field) if row.get("end") == line["end"] and picture["kind"] == "sec" else None
        if not candidates or observed:
            candidates = management_review.execution(
                line,
                company,
                today,
                kind=kind,
                receipts=data.get("outlookReceipts"),
                extra=data.get("guidanceUpdates"),
                observed=observed,
            )
        linked = [
            x
            for x in candidates
            if x.get("linked") and issuer_url(x.get("url"), cik) and valid_date(x.get("issued"), today, 5 * 366)
        ]
        if linked:
            for g in linked:
                nominal = periods.get((g["issued"], g["url"], g["end"]))
                if nominal:
                    g["fiscal"] = nominal
            output[kind] = dict(
                summary=management_review.summarize(linked),
                latest=sorted(linked, key=lambda x: x["end"])[-4:],
                mirror=picture["kind"] == "public",
                observed=bool(observed),
            )
    release = operations.get("release") or {}
    if not release.get("archived"):
        # New exhibits can precede the daily guidance archive.
        output["recent"] = [x for x in release.get("goals", []) if x["end"] >= str(today)]
    return output


def calendar(item, stock, docs, operations, goals, now):
    """Do not turn a scheduled date into a confirmed milestone."""
    today = now.date()
    if item.get("conflict"):
        return []
    dates = []
    fund = stock.get("fund") or {}
    earnings = fund.get("earnings") or {}
    detail = earnings.get("next_detail") or {}
    next_day = detail.get("kst") or earnings.get("next")
    if (
        not earnings.get("stale")
        and valid_date(fund.get("fetched"), today, 7)
        and valid_date(next_day, today + dt.timedelta(days=160), 160)
    ):
        dates.append(
            dict(
                kind="earnings",
                date=next_day,
                kst=bool(detail.get("kst")),
                text="다음 실적 발표 예상일",
                url=f"https://finance.yahoo.com/quote/{item['ticker']}/",
            )
        )
    for kind in ("quarter", "year"):
        for x in goals.get(kind, {}).get("latest", []):
            if x["state"] == "pending" and x["end"] >= str(today) and not x.get("fiscal"):
                dates.append(
                    dict(
                        kind=kind,
                        date=x["end"],
                        text=("분기" if kind == "quarter" else "연간") + " 매출 전망 대상 기간 종료",
                        url=x["url"],
                    )
                )
    for x in goals.get("recent", []):
        if not x.get("fiscal") and not any(x["end"] == d["date"] and x["kind"] == d["kind"] for d in dates):
            dates.append(
                dict(
                    kind=x["kind"],
                    date=x["end"],
                    text=("분기" if x["kind"] == "quarter" else "연간") + " 매출 전망 대상 기간 종료",
                    url=x["url"],
                )
            )
    thesis = stock.get("thesis") or {}
    if valid_date(thesis.get("updated"), today, 150):
        for event in thesis.get("milestones", []):
            if event.get("status") in ("완료", "취소"):
                continue
            ref = attributed(event, thesis.get("sources", []), item.get("cik"), today)
            if ref and event.get("what") and event.get("when"):
                dates.append(
                    dict(
                        kind="milestone",
                        when=event["when"],
                        text=event["what"],
                        status=event.get("status"),
                        asof=thesis["updated"],
                        url=ref["url"],
                    )
                )
    return sorted(dates, key=lambda x: x.get("date", "9999"))[:7]


def domestic(item, record, now):
    """The isolated DART step publishes after fetch_data. Read its last dated result on the next pass."""
    if item["market"] != "kr" or not record or not re.fullmatch("[0-9]{8}", str(record.get("corp", ""))):
        return {}
    checked = timestamp(record.get("checked"))
    if not checked or not dt.timedelta(0) <= now - checked <= dt.timedelta(days=14):
        return {}
    rows = {}
    for x in [*(record.get("periodic") or []), *(record.get("material") or [])]:
        receipt = x.get("receipt")
        if (
            not re.fullmatch(r"[0-9]{14}", str(receipt))
            or not valid_date(x.get("date"), checked.date(), 730)
            or not x.get("title")
        ):
            continue
        rows[receipt] = dict(
            acc=receipt,
            form=x["title"][:130],
            date=x["date"],
            labels=[],
            codes=[],
            url="https://dart.fss.or.kr/dsaf001/main.do?rcpNo=" + receipt,
        )
    if not rows:
        return {}
    return dict(
        corp=record["corp"],
        checked=record["checked"],
        stale=bool(record.get("stale")),
        filings=sorted(rows.values(), key=lambda x: (x["date"], x["acc"]), reverse=True)[:10],
    )


def articles(stock, now):
    seen = set()
    result = []
    for x in (stock.get("news") or {}).get("items", []):
        at = timestamp(x.get("at"))
        if (
            not at
            or not dt.timedelta(0) <= now - at <= dt.timedelta(days=7)
            or not x.get("named")
            or not x.get("url")
            or x["url"] in seen
            or not issuer_url(x["url"], None)
            or x.get("dup_of")
        ):
            continue
        title = x.get("title_ko") or x.get("title")
        if title:
            seen.add(x["url"])
            result.append(dict(at=x["at"], title=title[:180], url=x["url"], publisher=x.get("publisher")))
    return sorted(result, key=lambda x: x["at"], reverse=True)[:3]


def amount(v, unit):
    suffix = "원" if unit == "KRW" else " 달러"
    for size, word in [(1e12, "조"), (1e8, "억"), (1e4, "만")]:
        if abs(v) >= size:
            return f"{v / size:,.2f}".rstrip("0").rstrip(".") + word + suffix
    return f"{v:,.0f}" + suffix


def reading(note):
    """Only assertions backed by displayed inputs. No generated business description or trade recommendation."""
    f = note["financial"]
    industry = note["industry"]
    op = note["operations"]
    q = (f.get("quarters") or [{}])[-1]
    result = dict(summary=[], challenges=[], tests=[])
    if f.get("blocked"):
        return result
    unit = f.get("currency")
    selling, risk, tests = result["summary"], result["challenges"], result["tests"]
    sales = q.get("growth")
    per = q.get("perGrowth")
    if finite(sales):
        sentence = f"분기 매출은 전년 동기 대비 {sales:+.1f}%"
        sentence += f", 주당 매출은 {per:+.1f}%입니다." if finite(per) else "입니다."
        selling.append(sentence)
    elif finite(q.get("revenue")):
        selling.append(f"분기 매출은 {amount(q['revenue'], unit)}입니다. 전년 동기 비교 기준을 확인 중입니다.")
    if f.get("aged") or f.get("mismatch") or f.get("newer") or f.get("waiting"):
        tests.append("후속 보고서의 연결 매출·설비투자와 회계 기간을 다시 대조해야 합니다.")
        return result
    drivers = op.get("drivers", {}).get("lines") or []
    if len(drivers) > 1:
        top = max(drivers, key=lambda x: x.get("points", 0))
        bottom = min(drivers, key=lambda x: x.get("points", 0))
        if finite(top.get("points")) and top["points"] > 0:
            lead = f"전체 매출 성장률에 {top['name']} 부문이 {top['points']:+.1f}%p 기여했습니다."
            if bottom is not top and finite(bottom.get("points")) and bottom["points"] < 0:
                lead += f" {bottom['name']} 부문은 {bottom['points']:+.1f}%p였습니다."
            selling.append(lead)
    if len(selling) < 2 and finite(q.get("marginDelta")):
        selling.append(
            f"영업이익률은 {q['margin']:.1f}%로 전년 동기 대비 {q['marginDelta']:+.1f}%p 변했습니다."
        )
    if finite(per) and finite(sales) and sales > 0 and per < sales and q.get("dilution", 0) > 0:
        risk.append(
            f"희석주식 수가 {q['dilution']:.1f}% 늘어 주당 매출 성장률이 전체 매출 성장률보다 {sales - per:.1f}%p 낮습니다."
        )
    for key, label in (("receivableGrowth", "매출채권"), ("inventoryGrowth", "재고")):
        if finite(sales) and finite(q.get(key)) and q[key] > max(0, sales):
            risk.append(
                f"{label} 증가율({q[key]:+.1f}%)이 매출 증가율을 웃돕니다. "
                + (
                    "대금 회수 지연과 결제 조건 변경을 확인하세요."
                    if key == "receivableGrowth"
                    else "신제품 준비와 판매 지연을 구분하세요."
                )
            )
    if finite(q.get("marginDelta")) and q["marginDelta"] < 0 and finite(sales) and sales > 0:
        risk.append(
            f"매출이 늘었지만 영업이익률은 {abs(q['marginDelta']):.1f}%p 낮아졌습니다. 원가와 고정비를 점검하세요."
        )
    if industry["key"] not in ("finance", "reit"):
        quality = f.get("quality") or {}
        if quality.get("cashChange", 0) > 0 and quality.get("free", 0) < 0:
            risk.append(
                f"최근 1년 잉여현금은 {amount(quality['free'], unit)}인데 현금 잔액은 {amount(quality['cashChange'], unit)} 늘었습니다. 증자·차입·자산 매각 내역을 확인하세요."
            )
        if finite(quality.get("coverage")) and quality["coverage"] < 1:
            risk.append("최근 1년 영업이익으로 이자비용을 충당하지 못했습니다. 현금과 차환 일정을 확인하세요.")
        if q.get("fcf", 0) < 0:
            why = (
                "영업현금보다 설비투자가 컸습니다."
                if q.get("ocf", -1) >= 0 and finite(q.get("capex"))
                else "영업 단계에서도 현금이 빠졌습니다."
                if q.get("ocf", 0) < 0
                else "영업현금과 투자 지출을 확인하세요."
            )
            risk.insert(0, f"분기 잉여현금은 {amount(q['fcf'], unit)}입니다. {why}")
            tests.append(
                "다음 분기 영업현금이 설비투자를 충당하는지, 부족분을 차입과 증자 중 무엇으로 메웠는지 확인하세요."
            )
        elif q.get("fcf", 0) > 0 and q.get("cashDelta", 0) > 0:
            selling.append(
                f"분기 잉여현금은 {amount(q['fcf'], unit)}입니다. 전년 동기보다 {amount(q['cashDelta'], unit)} 늘었습니다."
            )
        if q.get("net_income", 0) > 0 and q.get("op_income", 0) < 0:
            risk.append("영업손실에도 순이익이 났습니다. 영업 외 손익의 반복 가능성을 확인하세요.")
    if finite(f.get("currentRatio")) and f["currentRatio"] < 1:
        risk.append("유동부채가 유동자산을 웃돕니다. 단기 만기와 차환 조건을 확인하세요.")
    if op.get("deferred"):
        x = op["deferred"]
        tests.append(
            f"유동 계약부채의 전년 대비 변화는 {x['rate']:+.1f}%입니다. 다음 분기 매출 인식과 신규 선수금이 함께 늘어나는지 보세요."
        )
    if finite(q.get("dilution")) and q["dilution"] > 0:
        tests.append("다음 분기 매출과 주당 매출의 성장률 차이가 좁혀지는지 확인하세요.")
    if op.get("newRelease"):
        tests.insert(
            0, "새 실적 발표를 확인했습니다. 발표 원문에서 사업 지표와 회사 전망을 다시 대조해야 합니다."
        )
    return result
