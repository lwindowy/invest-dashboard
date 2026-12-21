"""Bounded, issuer-specific versions. Daily price noise does not overwrite a thesis checkpoint."""

import datetime as dt

import watch_benchmarks
from review_prices import finite, positive
from watch_case import amount
from watch_sources import iso, timestamp

MAX_HISTORY = 16
MOVE = 15
BASIS = ("revenue", "growth", "perGrowth", "margin", "fcf", "cash", "debt", "dilution")
FIELDS = {
    "revenue": "분기 매출",
    "growth": "매출 성장률",
    "perGrowth": "주당 매출 성장률",
    "margin": "영업이익률",
    "fcf": "분기 잉여현금",
    "cash": "현금",
    "debt": "총차입금",
    "dilution": "희석주식 수 전년비",
}


def eligible(report):
    f = report["financial"]
    return bool(f.get("quarters")) and not any(
        f.get(k) for k in ("blocked", "aged", "newer", "mismatch", "waiting")
    )


def signals(note):
    if not eligible(note):
        return []
    q = note["financial"]["quarters"][-1]
    parts = [
        ("growth", "매출 성장", "%"),
        ("perGrowth", "주당 성장", "%"),
        ("marginDelta", "이익률 변화", "%p"),
        ("cashDelta", "잉여현금 변화", note["financial"]["currency"]),
    ]
    if note.get("industry", {}).get("key") in ("finance", "reit"):
        parts = parts[:2]
    return [dict(key=k, label=label, unit=unit, value=q[k]) for k, label, unit in parts if finite(q.get(k))]


def material(docs):
    found = []
    for d in docs:
        if (
            d["form"] in ("8-K", "8-K/A")
            and not (set(d.get("codes") or []) - {"7.01", "8.01", "5.07"})
            and not d["form"].endswith("/A")
        ):
            continue
        found.append(d)
    return found


def next_check(now, anchor, days):
    elapsed = (now - anchor).total_seconds()
    interval = days * 86400
    return iso(anchor + dt.timedelta(seconds=interval * (1 + int(elapsed // interval))))


def anchor_price(note):
    v = note.get("valuation") or {}
    if v.get("retained") or not v.get("asof") or not positive(v.get("price")):
        return {}
    return {k: v[k] for k in ("price", "asof", "currency", "forward_per", "salesMultiple") if k in v}


def event(kind, text, url=None):
    return {"kind": kind, "text": text, **({"url": url} if url else {})}


def changes(f, prior):
    end = f["end"]
    q = f["quarters"][-1]
    snap = {k: q[k] for k in BASIS if finite(q.get(k))}
    snap.update(end=end, kind=f["kind"], currency=f["currency"])
    document = f.get("document") or {}
    if document.get("url"):
        snap["url"] = document["url"]
    if not prior or prior.get("currency") != snap["currency"]:
        return snap, [event("quarter", end + " 결산 실적을 처음 대조했습니다.", snap.get("url"))]
    if end < prior["end"]:
        return prior, []
    update = end > prior["end"]
    entries = []
    for field in BASIS:
        if field not in prior or field not in snap or prior[field] == snap[field]:
            continue
        old, current = prior[field], snap[field]

        def show(v):
            return (
                f"{v:+.1f}%"
                if field in ("growth", "perGrowth", "margin", "dilution")
                else amount(v, snap["currency"])
            )

        if show(old) != show(current):
            entries.append(f"{FIELDS[field]} {show(old)} → {show(current)}")
    if update:
        label = f"{prior['end']} → {end} 새 결산"
    elif prior["kind"] != snap["kind"]:
        label = f"{end} 결산 자료 출처 변경"
    elif entries:
        label = f"{end} 같은 결산의 수치 변경"
    else:
        return {**prior, **snap}, []
    line = " · ".join([label] + entries[:5])
    return (snap if update else {**prior, **snap}), [event("quarter", line, snap.get("url"))]


def goal_snapshot(note):
    result = {}
    for kind in ("quarter", "year"):
        for g in note.get("goals", {}).get(kind, {}).get("latest", []):
            final = (g.get("revisions") or [g])[-1]
            result[kind + "/" + (g.get("fiscal") or g["end"])] = dict(
                kind=kind,
                end=g["end"],
                fiscal=g.get("fiscal"),
                low=final["low"],
                high=final["high"],
                url=final["url"],
                state=g["state"],
                actual=g.get("actual"),
            )
    for g in note.get("goals", {}).get("recent", []):
        key = g["kind"] + "/" + g["end"]
        existing = result.get(key)
        if not existing:
            result[key] = dict(
                kind=g["kind"],
                end=g["end"],
                low=g["low"],
                high=g["high"],
                url=g["url"],
                state="pending",
                actual=None,
            )
    return result


def compare_goals(new, previous):
    diffs = []

    def span(z):
        return f"{z['low']:,.2f}~{z['high']:,.2f}"

    for key, x in new.items():
        old = previous.get(key)
        label = x["end"] + (" 연간" if x["kind"] == "year" else " 분기")
        if x.get("fiscal"):
            label = f"{x['fiscal'][:4]}년 {int(x['fiscal'][5:7]) // 3}분기"
        if not old:
            diffs.append(event("guidance", f"{label} 매출 목표 {span(x)}백만 달러를 확인했습니다.", x["url"]))
        elif (x["low"], x["high"]) != (old["low"], old["high"]):
            diffs.append(
                event("guidance", f"{label} 매출 목표 변경 · {span(old)} → {span(x)}백만 달러", x["url"])
            )
        if x.get("actual") is not None and old and x["actual"] != old.get("actual"):
            state = {"below": "하단 미달", "above": "상단 초과", "inside": "범위 내"}.get(x["state"], "대조 중")
            diffs.append(
                event(
                    "guidance", f"{label} 실제 매출 {x['actual']:,.2f}백만 달러 · 최초 목표 {state}", x["url"]
                )
            )
    return diffs


def compare_evidence(note, baseline, diffs):
    op = note.get("operations") or {}
    balances = op.get("balances") or {}
    if balances and not balances.get("previous"):
        state = [balances["end"], balances["url"], balances["rows"]]
        if baseline.get("balances") != state:
            changes = [f"{p['label']} {p['rate']:+.1f}%" for p in balances["rows"][:3]]
            diffs.append(
                event("report", balances["end"] + " 영업 지표 전년비 · " + " · ".join(changes), balances["url"])
            )
            baseline["balances"] = state
    release = op.get("release") or {}
    old = baseline.get("release") or {}
    if release and not release.get("archived"):
        fresh = {k: release[k] for k in ("issued", "acc", "measures", "url")}
        if fresh != old and fresh["issued"] >= old.get("issued", ""):
            previous = {v["id"]: v for v in old.get("measures", [])}
            changes = []
            for x in fresh["measures"]:
                before = previous.get(x["id"])
                if not before or before["value"] == x["value"] or before["unit"] != x["unit"]:
                    continue

                def display(v):
                    return amount(v, "USD") if x["unit"] == "USD" else str(v) + x["unit"]

                changes.append(f"{x['label']} {display(before['value'])} → {display(x['value'])}")
            diffs.append(
                event("report", " · ".join([release["issued"] + " 발표문 대조"] + changes[:3]), fresh["url"])
            )
            baseline["release"] = fresh
    goals = goal_snapshot(note)
    if goals:
        diffs.extend(compare_goals(goals, baseline.get("goals") or {}))
        baseline["goals"] = goals
    identity = note.get("identity") or {}
    if identity.get("business") and not identity.get("outdated"):
        key = [identity.get(k, {}).get("text") for k in ("business", "edge", "risk")]
        if baseline.get("profile") != key:
            diffs.append(
                event(
                    "profile", "기업 소개·경쟁우위·위험 근거를 반영했습니다.", identity["business"].get("url")
                )
            )
        baseline["profile"] = key
    people = note.get("leadership", {}).get("people") or []
    if people:
        current = sorted([p["name"], p["role"]] for p in people)
        if baseline.get("people") and baseline["people"] != current:
            diffs.append(
                event(
                    "people",
                    "경영진 명단 또는 직함이 바뀌었습니다. 임원 공시와 대조해 보세요.",
                    people[0].get("url"),
                )
            )
        baseline["people"] = current
    date = next((x for x in note.get("dates", []) if x["kind"] == "earnings"), None)
    if date:
        old = baseline.get("earnings")
        if old and old != date["date"]:
            diffs.append(event("calendar", f"예상 실적 발표일 {old} → {date['date']}", date.get("url")))
        baseline["earnings"] = date["date"]


def update(item, note, now):
    """Compare the last observed values, not a stale response against an empty one."""
    stamp = iso(now)
    started = timestamp(item["started"])
    note["signals"] = signals(note)
    baseline = dict(item.get("baseline") or {})
    history = list(item.get("history") or [])
    initial = not history
    before = item.get("report") or {}
    diffs = []
    docs = material(note.get("filings") or [])
    tracked = baseline.get("accessions", [])
    if tracked and docs:
        added = [d for d in docs if d["acc"] not in tracked and d["date"] >= baseline.get("latestDoc", "")]
        for d in added[:3]:
            text = " · ".join([d["date"] + " " + d["form"]] + d.get("labels", []))
            diffs.append(event("filing", text, d["url"]))
    if docs:
        baseline["accessions"] = list(dict.fromkeys([x["acc"] for x in docs] + tracked))[:35]
        baseline["latestDoc"] = max(docs[0]["date"], baseline.get("latestDoc", ""))
    valid = eligible(note)
    if valid:
        current, accounts = changes(note["financial"], baseline.get("quarter"))
        baseline["quarter"] = current
        if compared := watch_benchmarks.compare(note, baseline, now):
            accounts.append(compared)
        diffs[0:0] = accounts
    if note["state"] != "hold":
        compare_evidence(note, baseline, diffs)
    if note["state"] == "hold" and before.get("state") != "hold":
        diffs.insert(0, event("hold", "정정·식별·통화 검증을 마칠 때까지 분석을 보류합니다."))
    if before.get("state") == "hold" and valid:
        diffs.insert(0, event("restore", "보류 사유를 벗어나 수치 대조를 재개했습니다."))
    confirmed = set(baseline.get("confirmed", []))
    check = {k for k, v in note["coverage"].items() if v}
    fresh = check - confirmed
    if fresh and not diffs and valid:
        diffs.append(event("coverage", f"자료 {len(fresh)}개 항목을 추가로 확인했습니다."))
    baseline["confirmed"] = sorted(check | confirmed)
    price = anchor_price(note)
    mark = baseline.get("price")
    if price and valid:
        if mark and price["asof"] >= mark["asof"] and price["currency"] == mark["currency"]:
            move = 100 * (price["price"] / mark["price"] - 1)
            if abs(move) >= MOVE - 1e-9:
                unit = "원" if price["currency"] == "KRW" else "달러"
                line = f"시세 {mark['price']:,.2f} → {price['price']:,.2f}{unit} ({move:+.1f}%). 가치 배수와 주식 분할 여부를 확인하세요."
                diffs.append(event("price", line))
                baseline["price"] = price
        else:
            baseline["price"] = price
    first = bool(valid and not item.get("firstReport"))
    complete = note["state"] == "ready" and not item.get("firstComplete")
    if first:
        item["firstReport"] = stamp
    if complete:
        item["firstComplete"] = stamp
    late = bool(now >= timestamp(item["deadline"]) and not item.get("firstReport"))
    if late and not baseline.get("delay"):
        diffs.insert(0, event("delay", "등록 후 24시간이 지났습니다. 자료가 확보될 때까지 재확인합니다."))
        baseline["delay"] = True
    weekly = timestamp(item.get("nextWeekly"))
    monthly = timestamp(item.get("nextMonthly"))
    cadence = "monthly" if monthly and now >= monthly else "weekly" if weekly and now >= weekly else None
    item["nextWeekly"] = next_check(now, started, 7)
    item["nextMonthly"] = next_check(now, started, 30)
    if initial or first:
        diffs = [
            event(
                "first",
                "최근 결산과 사업 가설을 처음 대조했습니다."
                if valid
                else "기업 추적을 시작했습니다. 공시와 재무를 확인합니다.",
            )
        ] + [x for x in diffs if x["kind"] in ("hold", "delay")]
    elif complete:
        diffs.append(event("complete", "주요 분석 항목을 모두 확인했습니다."))
    if not initial and cadence and not diffs and valid:
        diffs.append(event(cadence, "정기 재검토에서 현재 확보한 주요 근거에 변화가 없습니다."))
    if diffs:
        revision = item.get("revision", 0) + 1
        snapshot = dict(
            at=stamp,
            number=revision,
            changes=diffs[:8],
            state=note["state"],
            total=len(note["coverage"]),
            known=len(check),
        )
        if valid:
            snapshot["quarter"] = baseline["quarter"]
            if price:
                snapshot["value"] = price
            for key in ("summary", "challenges", "tests"):
                lines = note["reading"].get(key) or []
                if lines:
                    snapshot[key] = lines[0]
        if cadence:
            snapshot["review"] = cadence
        snapshots = [snapshot] + history
        # Keep the initial observation through rotations. Serial numbers never reset in place.
        item.update(
            history=snapshots
            if len(snapshots) <= MAX_HISTORY
            else snapshots[: MAX_HISTORY - 1] + snapshots[-1:],
            revision=revision,
            changed=stamp,
        )
    item["baseline"] = baseline
    item.update(report=note, evaluated=stamp)
    item.pop("interrupted", None)
