"""AI 뉴스 분류 결과(news_ai.json)를 다루는 곳: 분류할 기사 목록 만들기, 결과 검사, 화면 데이터에 붙이기.

흐름
1. 30분 갱신(GitHub)이 아직 분류하지 않은 기사를 data/news_queue.json 으로 내보낸다.
2. Claude 예약 작업(미국 장 시간대에 하루 4번)이 그 목록을 읽고 기사마다 한국어 제목·중요도·유형·사건 이름을 붙이고,
   종목별 '이번 달 요약'을 써서 news_ai.json 으로 ai-results 브랜치에 저장한다.
   지시문: config/ai_tasks/news_classify.md
3. 다음 30분 갱신이 그 파일을 받아 검사(validate)한 뒤 뉴스에 붙인다. 검사에 걸린 항목은 버린다.

누가 분류하든(예약 작업이든, 나중에 API든) 파일 형식은 같다. AI는 숫자를 만들지 않고 판단과 요약만 한다.

검사·병합 명령(예약 작업이 저장 전에 돌린다):
    python scripts/news_ai.py check  <news_ai.json> --queue <news_queue.json>
    python scripts/news_ai.py check  <새 결과.json> --queue <news_queue.json> --old <기존 news_ai.json>
    python scripts/news_ai.py merge  <기존 news_ai.json> <새 결과.json> --queue <news_queue.json> -o <저장할 파일>
"""
import argparse
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

TYPES = ["실적", "가이던스", "M&A", "자사주 매입", "배당", "규제", "소송", "경영진 변동", "구조조정", "기타"]
KEEP_DAYS = 62          # 분류 결과를 남겨 두는 기간 (이번 달 요약에 지난 기사도 쓰려고 두 달 가까이)
QUEUE_DAYS = 7          # 이보다 오래된 기사는 분류하지 않는다
FILE_URL = "https://raw.githubusercontent.com/{repo}/ai-results/news_ai.json"


def news_id(url, ticker):
    """기사 번호. 같은 기사가 여러 종목에 붙으면 종목마다 중요도가 달라서 종목을 함께 넣는다."""
    return hashlib.sha1(f"{ticker}|{url}".encode("utf-8")).hexdigest()[:12]


KST = dt.timezone(dt.timedelta(hours=9))


def norm_title(t):
    return " ".join(re.findall(r"[^\W_]+", (t or "").casefold()))


def has_hangul(t):
    return isinstance(t, str) and bool(re.search(r"[가-힣]", t))


def timestamp(value):
    try:
        d = dt.datetime.fromisoformat(value)
        return d.astimezone(KST) if d.tzinfo is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def valid_url(value):
    return isinstance(value, str) and re.fullmatch(r"https?://[^\s/?#]+[^\s]*", value) is not None


def same_source(item, source):
    return all(item.get(k) == source.get(k) for k in ("ticker", "title", "url", "publisher", "at"))


def build_queue(data, ai, now):
    """Queue unclassified or untranslated current headlines, once per URL and ticker."""
    accepted, _ = validate(ai)
    floor = now - dt.timedelta(days=QUEUE_DAYS)
    items, seen = [], set()
    for t, s in data["stocks"].items():
        for n in (s.get("news") or {}).get("items", []):
            at = timestamp(n.get("at"))
            if not at or not floor <= at <= now or not valid_url(n.get("url")) or not n.get("title"):
                continue
            i = news_id(n["url"], t)
            old = accepted["items"].get(i)
            if i in seen or (old and old["title"] == n["title"] and has_hangul(old.get("title_ko"))):
                continue
            seen.add(i)
            items.append({"id": i, "ticker": t, "company": s.get("name"), "long_name": (s.get("fund") or {}).get("long_name"),
                          "title": n["title"], "publisher": n.get("publisher"), "at": n.get("at"), "url": n["url"],
                          "title_names_company": bool(n.get("named"))})
    return {"generated_at": now.isoformat(timespec="minutes"), "types": TYPES, "count": len(items), "items": items,
            "instructions": "config/ai_tasks/news_classify.md"}


def mapping(value, label, problems):
    if isinstance(value, dict):
        return value
    problems.append(f"{label} 형식 오류")
    return {}


def validate(ai, known=None, *, history=None, pending=None):
    """New articles require the exact queue source. Only summaries can cite saved articles."""
    problems, items = [], {}
    ai = mapping(ai, "뉴스 결과", problems)
    for i, it in mapping(ai.get("items", {}), "기사 목록", problems).items():
        why = None
        if not isinstance(it, dict) or not valid_url(it.get("url")) or news_id(it["url"], it.get("ticker")) != i:
            why = "id가 기사 주소와 맞지 않음"
        elif known is not None and (i not in known or not same_source(it, known[i])):
            why = "분류 대기 목록의 원문과 불일치"
        elif type(it.get("importance")) is not int or not 1 <= it["importance"] <= 5:
            why = "중요도가 1~5 정수가 아님"
        elif it.get("type") not in TYPES:
            why = "유형이 목록에 없음"
        elif not all(isinstance(it.get(k), str) and it[k].strip() for k in ("ticker", "title")):
            why = "종목·제목 없음"
        elif not timestamp(it.get("at")):
            why = "기사 시각 확인 필요"
        elif any(it.get(k) is not None and not isinstance(it[k], str)
                 for k in ("publisher", "event", "reason", "classified_at")):
            why = "매체·사건·근거·분류 시각의 형식 오류"
        if why:
            problems.append(f"{i}: {why}")
            continue
        items[i] = {k: it.get(k) for k in ("ticker", "title", "title_ko", "url", "publisher", "at", "importance", "type", "event", "reason", "classified_at")}
        items[i]["event"] = (items[i]["event"] or "").strip()[:80]
        items[i]["reason"] = (items[i]["reason"] or "")[:200]
        ko = it.get("title_ko")
        if ko and not has_hangul(ko):
            problems.append(f"{i}: 한국어 제목에 한글이 없어 뺌 (기사는 남김)")
        items[i]["title_ko"] = ko.strip()[:200] if has_hangul(ko) else None
    sources = {**(history or {}), **items}
    monthly = {}
    for t, m in mapping(ai.get("monthly", {}), "월간 요약", problems).items():
        if (not isinstance(m, dict) or not isinstance(m.get("lines"), list) or
                not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(m.get("month", "")))):
            problems.append(f"요약 {t}: 형식 오류")
            continue
        lines = []
        for ln in m["lines"]:
            if (not isinstance(ln, dict) or not isinstance(ln.get("text"), str) or not ln["text"].strip()
                    or not isinstance(ln.get("sources"), list)):
                problems.append(f"요약 {t}: 문장 또는 출처 목록 형식 오류")
                continue
            ids = list(dict.fromkeys(x for x in ln["sources"] if isinstance(x, str)))
            srcs = [s for s in ids if s in sources and sources[s]["ticker"] == t and
                    timestamp(sources[s]["at"]).strftime("%Y-%m") == m["month"]]
            # A queue-only preflight has no access to the prior archive. Do not trust unknown IDs.
            deferred = [s for s in ids if pending is not None and s not in sources and
                        re.fullmatch("[a-f0-9]{12}", s) and s not in (known or {})]
            if deferred:
                pending.append(f"{t} · 기존 기사 {len(deferred)}건은 병합 때 대조")
            if not srcs:
                if not deferred:
                    problems.append(f"요약 {t}: 같은 종목·월의 출처 기사가 없는 문장을 뺌")
                continue
            lines.append({"text": ln["text"][:300], "sources": srcs[:5]})
        if lines:
            monthly[t] = {"month": m["month"], "lines": lines[:5], "updated_at": m.get("updated_at")}
    return {"version": 1, "updated_at": ai.get("updated_at") if timestamp(ai.get("updated_at")) else None,
            "by": ai.get("by") if isinstance(ai.get("by"), str) else None, "items": items, "monthly": monthly}, problems


def merge(old, new, known, now):
    """Combine validated articles and reuse only verified, retained same-issuer monthly sources."""
    old_v, _ = validate(old)
    floor = now - dt.timedelta(days=KEEP_DAYS)
    prior = {i: it for i, it in old_v["items"].items() if floor <= timestamp(it["at"]) <= now}
    new_v, problems = validate(new, known, history=prior)
    stamp = now.isoformat(timespec="minutes")
    items = prior.copy()
    for i, it in new_v["items"].items():
        if floor <= timestamp(it["at"]) <= now:
            items[i] = {**it, "classified_at": it.get("classified_at") or stamp}
        else:
            problems.append(f"{i}: 보관 기간 밖의 기사")
    monthly = {**old_v["monthly"], **new_v["monthly"]}
    result, more = validate({"items": items, "monthly": monthly, "updated_at": stamp, "by": new_v.get("by") or old_v.get("by")})
    return result, problems + more


def apply(data, ai):
    """검사를 통과한 결과를 화면 데이터에 붙인다: 기사마다 중요도·유형, 같은 사건 묶기, 이번 달 요약."""
    ai, problems = validate(ai)
    got = ai["items"]
    for t, s in data["stocks"].items():
        news = s.get("news") or {}
        groups, unique = {}, {}
        for n in news.get("items") or []:
            if not valid_url(n.get("url")) or not isinstance(n.get("title"), str):
                continue
            i = news_id(n["url"], t)
            if i in unique:
                continue
            unique[i] = n
            n["id"] = i
            for key in ("dup_of", "importance", "type", "event", "reason", "title_ko"):
                n.pop(key, None)
            c = got.get(i)
            if c and c["title"] != n["title"]:
                c = None
            if c:
                n.update({"importance": c["importance"], "type": c["type"], "event": c.get("event"), "reason": c.get("reason")})
                if c.get("title_ko"):
                    n["title_ko"] = c["title_ko"]
            # 같은 사건(AI가 붙인 사건 이름) 또는 같은 제목이면 한 묶음으로 본다
            key = (c.get("event") or "").strip().lower() if c and c.get("event") else norm_title(n["title"])
            groups.setdefault(key or i, []).append(n)
        news["items"] = list(unique.values())
        for g in groups.values():   # 묶음마다 가장 중요한(같으면 가장 최근) 기사 하나만 보이고 나머지는 그 아래로 접는다
            g.sort(key=lambda n: (n.get("importance") or 9, -(timestamp(n["at"]).timestamp() if timestamp(n.get("at")) else 0)))
            for n in g[1:]:
                n["dup_of"] = g[0]["id"]
        s.pop("news_month", None)
        if t in ai["monthly"]:
            m = ai["monthly"][t]
            s["news_month"] = {**m, "sources": {i: {k: got[i][k] for k in ("title", "title_ko", "url", "publisher", "at")} for ln in m["lines"] for i in ln["sources"]}}
    data["news_ai"] = {"updated_at": ai.get("updated_at"), "by": ai.get("by"), "classified": len(got), "problems": len(problems)}
    return problems


def load(path):
    obj = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"{Path(path).name} 파일 형식 오류")
    return obj


def load_queue(path):
    queue = load(path)
    rows = queue.get("items")
    if not isinstance(rows, list) or queue.get("count", len(rows)) != len(rows):
        raise ValueError("분류 대기 목록이 없거나 개수가 맞지 않습니다.")
    known = {}
    for row in rows:
        if (not isinstance(row, dict) or not valid_url(row.get("url")) or
                not row.get("ticker") or row.get("id") != news_id(row["url"], row["ticker"]) or row["id"] in known):
            raise ValueError("분류 대기 목록의 기사 식별자가 잘못됐거나 중복됐습니다.")
        known[row["id"]] = row
    return known


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--queue")
    c.add_argument("--old", help="병합과 같은 방식으로 기존 월간 출처까지 검사")
    m = sub.add_parser("merge")
    m.add_argument("old")
    m.add_argument("new")
    m.add_argument("--queue", required=True)
    m.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    try:
        known = load_queue(a.queue) if a.queue else None
        now = dt.datetime.now(KST)
        if a.cmd == "check" and not a.old:
            pending = [] if known is not None else None
            res, problems = validate(load(a.file), known, pending=pending)
            for issue in pending or []:
                print("확인 대기:", issue)
        else:
            if known is None:
                ap.error("--old 사용 시 --queue가 필요합니다.")
            res, problems = merge(load(a.old), load(a.new if a.cmd == "merge" else a.file), known, now)
            if a.cmd == "merge":
                out = Path(a.out)
                temp = out.with_suffix(out.suffix + ".tmp")
                temp.write_text(json.dumps(res, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
                temp.replace(out)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    for problem in problems:
        print("버림:", problem)
    print(f"통과: 기사 {len(res['items'])}개, 이번 달 요약 {len(res['monthly'])}종목, 버림 {len(problems)}건")


if __name__ == "__main__":
    main()
