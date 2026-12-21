"""A small set of unit- and scope-bound observations from first-party earnings material.

Do not store press-release text, treat management targets as actuals, infer
contract performance from sales, or mix a segment with the consolidated group.
"""

import datetime as dt
import re
from decimal import Decimal

import management_guidance as guidance
import watch_outlooks
from watch_sources import archive_link, valid_date

# CIK, metric id, Korean description, stage, scoped phrase, default unit.
# The dollar pattern converts both millions and billions to USD. Other units are
# fixed by the surrounding phrase. One unambiguous value per metric and source.
CASH = r"\$(?P<v>\d+(?:,\d{3})*(?:\.\d+)?) (?P<scale>million|billion)\b(?! (?:to|or|and) \$)"
COUNT = r"(?P<v>\d+(?:,\d{3})*(?:\.\d+)?)"
RULES = [
    (
        1878848,
        "ai",
        "AI 클라우드 분기 매출",
        "실적",
        r"AI Cloud quarterly revenue increased [\d.]+% sequentially to " + CASH.replace(r"\b", r"(?=\b|\d)"),
        "USD",
    ),
    (
        1878848,
        "aiMargin",
        "AI 클라우드 매출총이익률",
        "실적",
        r"AI Cloud segment gross margin of " + COUNT + r"%",
        "%",
    ),
    (1878848, "power", "확보한 전력 하한", "공급", r">\s*" + COUNT + r"\s*GW of secured power", "GW 초과"),
    (
        1878848,
        "irenBacklog",
        "계약 매출 잔액",
        "계약",
        r"Revenue backlog increased [\d.]+% sequentially to " + CASH,
        "USD",
    ),
    (
        1819994,
        "launches",
        "발사 대기 물량",
        "계약",
        r"total launch backlog (?:of|to) " + COUNT + r" launches\b",
        "회",
    ),
    (
        1819994,
        "launchValue",
        "신규 발사 계약액 약",
        "계약",
        r"Approximately " + CASH + r" in new launch contracts signed",
        "USD",
    ),
    (
        1045810,
        "dc",
        "데이터센터 매출",
        "실적",
        r"Data Center revenue of " + CASH + r", (?:up|down) [\d.]+% from a year ago",
        "USD",
    ),
    (
        2488,
        "dc",
        "데이터센터 부문 매출",
        "실적",
        r"Data Center segment revenue was (?:a record )?" + CASH + r", (?:up|down) [\d.]+% year-over-year",
        "USD",
    ),
    (
        1321655,
        "comm",
        "미국 민간 매출",
        "실적",
        r"U\.S\. commercial revenue (?:grew|increased) [\d.]+% year-over-year (?:and [\d.]+% quarter-over-quarter )?to "
        + CASH,
        "USD",
    ),
    (
        1321655,
        "rdv",
        "미국 민간 남은 계약가치",
        "계약",
        r"U\.S\. commercial remaining deal value \(“RDV”\) of " + CASH,
        "USD",
    ),
    (
        1769628,
        "active",
        "실제 가동 전력 하한",
        "가동",
        r"of active power to reach over " + COUNT + r" GW\b",
        "GW 초과",
    ),
    (
        1769628,
        "contracted",
        "전력 계약 하한",
        "계약",
        r"total contracted power more than [\d.,]+ MW to over " + COUNT + r" GW\b",
        "GW 초과",
    ),
    (
        1341439,
        "oracleRpo",
        "미이행 계약액",
        "계약",
        r"Remaining Performance Obligations, or RPO, ended the quarter at " + CASH,
        "USD",
    ),
    (1824920, "ionqBacklog", "수주잔고", "계약", r"as Backlog Grows to " + CASH, "USD"),
    (
        2007825,
        "qubits",
        "단일 연산에 시연한 논리 큐비트",
        "기술",
        r"Infleqtion demonstrated "
        + COUNT
        + r" entangled logical qubits working together in a single computation",
        "개",
    ),
    (
        1801368,
        "ndprMade",
        "산화 네오디뮴·프라세오디뮴 생산",
        "가동",
        r"NdPr production of " + COUNT + r" metric tons\b",
        "톤",
    ),
    (
        1801368,
        "ndprSold",
        "산화 네오디뮴·프라세오디뮴 판매",
        "실적",
        r"NdPr sales of " + COUNT + r" metric tons\b",
        "톤",
    ),
    (
        1181412,
        "external",
        "외부 고객 발사",
        "가동",
        r"We completed " + COUNT + r" customer launches during",
        "회",
    ),
    (
        1181412,
        "subs",
        "스타링크 개인 가입자",
        "수요",
        r"r\s?eached " + COUNT + r" million Starlink c\s?onsumer subscribers",
        "백만 명",
    ),
    (
        1318605,
        "deliveries",
        "차량 인도",
        "실적",
        r"\bTotal deliveries\(\d\) (?:[\d,]+ ){4}" + COUNT + r" -?[\d.]+%",
        "대",
    ),
    (
        1318605,
        "produced",
        "차량 생산",
        "가동",
        r"\bTotal production\(\d\) (?:[\d,]+ ){4}" + COUNT + r" -?[\d.]+%",
        "대",
    ),
    (
        None,
        "rpo",
        "미이행 계약액",
        "계약",
        r"remaining performance obligations (?:\([“\x22\']?RPO[s”\x22\']*\) )?(?:were|was|totaled|reached) "
        + CASH,
        "USD",
    ),
    (
        None,
        "arr",
        "연간 반복 매출 지표",
        "수요",
        r"annual recurring revenue (?:\([“\x22\']?ARR[”\x22\']?\) )?(?:was|totaled|reached) " + CASH,
        "USD",
    ),
    (
        None,
        "backlog",
        "발표 수주잔고",
        "계약",
        r"(?:total|revenue) backlog (?:\d )?(?:was|totaled|stood at|reached) " + CASH,
        "USD",
    ),
    (
        None,
        "backlogApprox",
        "발표 수주잔고 약",
        "계약",
        r"(?:total|revenue) backlog (?:\d )?(?:was|totaled|stood at|reached) approximately " + CASH,
        "USD",
    ),
    (
        None,
        "retention",
        "순매출 유지율",
        "수요",
        r"(?:dollar-based net retention rate|net revenue retention rate) (?:was|of|reached) " + COUNT + r"%",
        "%",
    ),
    (
        None,
        "users",
        "일간 활성 사용자",
        "수요",
        r"daily active users (?:\([“\x22\']?DAUs?[”\x22\']?\) )?(?:were|totaled|reached) "
        + COUNT
        + r" million\b",
        "백만 명",
    ),
    (
        None,
        "monthly",
        "월간 활성 사용자",
        "수요",
        r"monthly active users (?:\([“\x22\']?MAUs?[”\x22\']?\) )?(?:were|totaled|reached) "
        + COUNT
        + r" million\b",
        "백만 명",
    ),
    (None, "orders", "신규 주문", "계약", r"(?:total|new) orders (?:were|totaled|reached) " + CASH, "USD"),
]
RULES = [
    (cik, key, label, stage, re.compile(pattern, re.IGNORECASE), unit)
    for cik, key, label, stage, pattern, unit in RULES
]


def metrics(cik, raw):
    """Keep the fiscal period separate. Do not scan tables of old metrics or legal disclaimers."""
    text = " ".join(raw[:48000].split())
    text = re.split(
        r"\b(?:Cautionary (?:Note|Statement)|Forward-Looking Statements|Safe Harbor Statement)\b",
        text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0][:20000]
    observed = []
    for issuer, key, label, stage, rx, unit in RULES:
        if issuer and issuer != cik:
            continue
        values = set()
        for match in rx.finditer(text):
            left = text[max(0, match.start() - 80) : match.start()]
            if key in ("comm", "dc", "launchValue", "orders") and re.search(
                r"\b(?:full[ -]year|year ended|fiscal year|annual)\b[^.?!•◦]{0,55}$", left, re.I
            ):
                continue
            # An unqualified balance from a divisional paragraph (for
            # example a subsidiary's contract revenue backlog) is unsafe.
            if key in ("backlog", "backlogApprox") and (
                left.strip()
                and not re.search(r"(?:[.!?•◦▪]|company(?:[’']s)?|consolidated)\s*$", left, re.I)
                and not (cik == 1769628 and re.search(r"\bFinancial Highlights\s*$", left, re.I))
            ):
                continue
            if key not in ("qubits", "ionqBacklog") and re.search(
                r"\b(?:expect\w*|guidance|projected|target\w*|prior year|last year|year ago|"
                r"previous quarter|formerly|compared (?:with|to)|pro forma|estimated|forecast\w*|"
                r"segment|excluding)\b[^.?!•]{0,58}$",
                left,
                re.IGNORECASE,
            ):
                continue
            if not issuer and re.search(
                r"(?:\b(?:international|domestic|commercial|government|product|services?|subscription|current|short.term|long.term|noncurrent|"
                r"cloud|segment|federal|division|organic|adjusted|contract)|[’']s)\s+$",
                left,
                re.IGNORECASE,
            ):
                continue
            v = Decimal(match["v"].replace(",", ""))
            scale = (match.groupdict().get("scale") or "").lower()
            multiplier = {"million": 10**6, "billion": 10**9, "": 1}[scale]
            if 0 < v * multiplier < 10**15 and (unit != "%" or v < 1000):
                values.add(v * multiplier)
        if len(values) == 1:
            n = next(iter(values))
            observed.append(
                dict(id=key, label=label, stage=stage, value=int(n) if int(n) == n else float(n), unit=unit)
            )
    if len([m for m in observed if m["id"] in ("backlog", "backlogApprox")]) > 1:
        observed = [m for m in observed if not m["id"].startswith("backlog")]
    return observed[:7]


def earnings(docs):
    return max(
        (d for d in docs if d["form"].removesuffix("/A") == "8-K" and "2.02" in d["codes"]),
        key=lambda d: (d["date"], d["acc"]),
        default={},
    )


def extract(ticker, cik, release, today, years=None):
    if not release or not cik or not valid_date(release.get("date"), today, 365):
        return {}
    url, issued, acc = release.get("url"), release["date"], release.get("acc")
    if not archive_link(cik, acc, url):
        return {}
    text = guidance.exhibit_text(release)
    if not text:
        return {}
    # A statement without a filing timestamp is useful for fiscal-year
    # alignment only once the original annual filing window has elapsed.
    past = dt.date.fromisoformat(issued) - dt.timedelta(days=150)
    basis = watch_outlooks.calendar_basis(
        [
            r["end"]
            for r in (years or [])
            if valid_date(r.get("end"), today, 5 * 366)
            and (r["end"] <= r["filed"] <= issued if r.get("filed") else r["end"] <= str(past))
        ]
    )
    ranges = guidance.extract(ticker, cik, issued, url, text)
    if not ranges and ticker not in guidance.ISSUERS:
        ranges = watch_outlooks.extract(ticker, cik, issued, url, text, basis)
    goals = [
        {
            "kind": "quarter" if kind == "fiscal" else kind,
            "issued": line[0],
            "end": line[1],
            "low": line[2],
            "high": line[3],
            "url": line[4],
            **({"fiscal": True} if kind == "fiscal" else {}),
        }
        for kind, line in ranges
    ]
    return dict(issued=issued, url=url, acc=acc, measures=metrics(cik, text), goals=goals)


def operating(item, data, row, company, picture, docs, today):
    t, cik = item["ticker"], item.get("cik")
    if not cik or item.get("conflict"):
        return {}
    release = (
        extract(t, cik, company.get("release"), today, company.get("annual"))
        if company.get("cik") == cik
        else {}
    )
    cached = (item.get("feed") or {}).get("exhibit") or {}
    if (
        valid_date(cached.get("issued"), today, 365)
        and archive_link(cik, cached.get("acc"), cached.get("url"))
        and cached["issued"] > release.get("issued", "")
    ):
        release = dict(cached)
    latest = earnings(docs)
    out = {}
    newer = bool(
        latest
        and (
            latest["date"] > release.get("issued", "")
            or latest["date"] == release.get("issued")
            and latest["acc"] != release.get("acc")
        )
    )
    if newer:
        out["newRelease"] = {k: latest[k] for k in ("date", "url", "acc")}
    end = picture.get("end", "")
    if release:
        out["release"] = dict(
            release,
            archived=bool(
                newer or not end or end > release["issued"] or not valid_date(release["issued"], today, 120)
            ),
        )
    for group in (data.get("sectorDemand") or {}).get("groups", {}).values():
        for example in group.get("items", []):
            if (
                example.get("t") == t
                and example.get("cik") == cik
                and valid_date(example.get("issued"), today, 210)
            ):
                out["review"] = dict(
                    example,
                    archived=bool(
                        example.get("archived")
                        or end > example["end"]
                        or latest.get("date", "") > example["issued"]
                    ),
                )
                break
    # Compare a confirmed current end and reconciled totals only.
    if not end or row.get("end") != end or picture.get("mismatch") or picture.get("blocked"):
        return out
    book = row.get("book") or {}
    drivers = book.get("drivers") or {}
    if (
        drivers.get("lines")
        and valid_date(drivers.get("filed"), today, 210)
        and sum(x["now"] for x in drivers["lines"]) == row["sales"]
        and sum(x["prior"] for x in drivers["lines"]) == row["base"]
    ):
        out["drivers"] = drivers
    balance = next(
        (x for x in reversed(row.get("obligations", [])) if x["end"] == end and x.get("acc") == row.get("acc")),
        None,
    )
    if balance and valid_date(balance.get("filed"), today, 210):
        out["orders"] = {
            k: balance[k] for k in ("now", "rate", "growth", "gap", "filed", "acc") if k in balance
        }
    deferred = row.get("demand") or {}
    if (
        deferred.get("tag") in ("ContractWithCustomerLiabilityCurrent", "DeferredRevenueCurrent")
        and valid_date(deferred.get("filed"), today, 210)
        and isinstance(deferred.get("rate"), (int, float))
    ):
        out["deferred"] = dict(
            acc=row["acc"],
            filed=deferred["filed"],
            rate=deferred["rate"],
            amount=deferred["amount"],
            previous=deferred["previous"],
        )
    evidence = book.get("evidence") or {}
    if (
        evidence.get("end") == end
        and evidence.get("sales") == row["sales"]
        and valid_date(evidence.get("date"), today, 210)
        and not newer
    ):
        out["evidence"] = {
            k: evidence[k] for k in ("date", "url", "question", "read", "proof", "break") if k in evidence
        }
    return out
