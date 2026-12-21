"""미국 SEC 공시(EDGAR)에서 받는 데이터: 최근 공시 목록, 내부자 매매(Form 4), 13F 보유 종목.

- 키가 필요 없는 공개 데이터다. SEC 안내에 따라 요청 사이에 잠깐 쉬고, 하루 한 번만 받는다.
- 이미 읽은 문서는 접수번호(accession)로 기억해 다시 받지 않는다.
- 한 종목·한 운용사가 실패해도 나머지는 계속한다.
"""
import datetime as dt
import math
import os
import re
import sys
from statistics import median
import time
import xml.etree.ElementTree as ET

import requests

AGENT = "invest-dashboard/1.0 (https://github.com/lwindowy/invest-dashboard)"
EXCHANGE = "https://www.sec.gov/files/company_tickers_exchange.json"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS = "https://data.sec.gov/submissions/"
PAUSE = 0.15

# 보여 줄 공시 종류와 한글 이름
FORMS = {
    "8-K/A": "수시공시 변경", "10-K": "연간보고서", "10-Q": "분기보고서", "8-K": "수시공시", "20-F": "연간보고서 (외국기업)", "6-K": "수시공시 (외국기업)",
    "S-1": "증권 신고서", "S-3": "증권 발행 신고", "S-3ASR": "증권 발행 신고", "F-3": "증권 발행 신고", "F-3ASR": "증권 발행 신고",
    "424B2": "증권 발행 (투자설명서)", "424B3": "증권 발행 (투자설명서)", "424B4": "증권 발행 (투자설명서)",
    "424B5": "증권 발행 (투자설명서)", "424B7": "증권 발행 (투자설명서)",
    "SC 13D": "5% 이상 대량 보유 (경영 참여)", "SC 13G": "5% 이상 대량 보유", "SCHEDULE 13D": "5% 이상 대량 보유 (경영 참여)", "SCHEDULE 13G": "5% 이상 대량 보유",
}
# 8-K 항목 번호의 뜻 (자주 나오는 것만)
ITEMS = {"1.01": "주요 계약 체결", "1.02": "주요 계약 종료", "2.01": "인수·매각 완료", "2.02": "실적 발표", "2.03": "채무 발생",
         "1.03": "파산·법정관리", "3.01": "상장유지 관련 통지", "4.01": "감사인 변경",
         "2.05": "구조조정", "3.02": "미등록 증권 판매", "4.02": "기존 재무제표 신뢰 철회", "5.02": "임원·이사 변동", "5.07": "주주총회 결과",
         "7.01": "공정공시", "8.01": "기타 사건"}
# Form 4 거래 코드
CODES = {"P": "매수(P)", "S": "매도(S)", "A": "회사로부터 받음", "M": "옵션 행사", "F": "세금 납부용 처분",
         "G": "증여", "C": "전환", "X": "옵션 행사", "D": "회사에 반납", "J": "기타"}


def headers():
    contact = os.getenv("SEC_CONTACT", "").strip()
    valid = len(contact) <= 200 and re.fullmatch(r"[A-Za-z0-9_.+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", contact)
    return {"User-Agent": AGENT + (f" {contact}" if valid else "")}


class EdgarRequests:
    """One fetch_data run. Keep the small shared indexes, never hundreds of reports."""

    def __init__(self, seconds=300):
        self.remaining = seconds
        self.failures = 0
        self.stopped = None
        self.indexes = {}
        self.verified = {}

    def get(self, url, timeout):
        if url in self.indexes:
            return self.indexes[url]
        if self.remaining < PAUSE + 1 and not self.stopped:
            self.stopped = "요청 시간 소진"
        if self.stopped:
            raise RuntimeError(f"이번 수집의 SEC 요청 중단 · {self.stopped}")
        start = time.monotonic()
        try:
            time.sleep(PAUSE)
            response = requests.get(url, headers=headers(), timeout=min(timeout, self.remaining - PAUSE),
                                    allow_redirects=False)
            self.failures = 0
            if response.status_code in (403, 429):
                self.stopped = f"HTTP {response.status_code}"
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError("SEC 응답 형식 확인 필요")
            if url in (TICKERS, EXCHANGE) or url.startswith(SUBMISSIONS):
                self.indexes[url] = response
            return response
        except requests.exceptions.ProxyError:
            self.stopped = "네트워크 연결 거절"
            raise RuntimeError(self.stopped) from None
        except (requests.Timeout, requests.ConnectionError, TimeoutError):
            self.failures += 1
            if self.failures >= 3:
                self.stopped = "연결 실패 3회 연속"
            raise
        finally:
            self.remaining -= time.monotonic() - start


_client = EdgarRequests()


def begin_collection():
    global _client
    _client = EdgarRequests()


def get(url, timeout=40):
    return _client.get(url, timeout)


def stopped():
    return _client.stopped


def verify_watch(config, previous, today):
    """Confirm known issuers on data.sec.gov before requesting any archive documents."""
    prior = (previous or {}).get("sec") or {}
    companies = prior.get("companies") or {}
    entries = config["watchlist"].get("us", [])
    if (prior.get("fetched") == str(today) and not prior.get("stale")
            and all(companies.get(e["ticker"]) and not companies[e["ticker"]].get("stale") for e in entries)):
        return
    for entry in entries:
        ticker = entry["ticker"]
        cik = (prior.get("companies") or {}).get(ticker, {}).get("cik")
        if not str(cik).isdigit() or stopped():
            continue
        try:
            filing = get(f"{SUBMISSIONS}CIK{int(cik):010d}.json", timeout=12).json()
            if (int(filing["cik"]) == int(cik) and ticker in filing["tickers"]
                    and isinstance(filing["tickers"], list) and filing.get("name")
                    and filing.get("filings", {}).get("recent", {}).get("form")):
                _client.verified[ticker] = (int(cik), filing["name"])
        except (KeyError, ValueError, TypeError, RuntimeError, requests.RequestException, TimeoutError):
            # The current official directory will be used for an unconfirmed or changed CIK.
            continue


def directory(tickers):
    # A previous snapshot is never proof that the ticker still belongs to the same company.
    if tickers and all(t in _client.verified for t in tickers):
        return _client.verified
    if EXCHANGE in _client.indexes:
        records = _client.indexes[EXCHANGE].json()["data"]
        if records:
            return {t: (int(cik), name) for cik, name, t, _ in records}
    listing = get(TICKERS).json().values()
    rows = {r["ticker"]: (int(r["cik_str"]), r.get("title")) for r in listing}
    if not rows:
        raise ValueError("SEC 종목 목록 없음")
    return rows


def watch_directory(tickers, warn, label):
    """A missing ticker in an incomplete response does not mean the issuer left EDGAR."""
    try:
        return directory(tickers), True
    except Exception as exc:
        warn(label, exc)
        confirmed = {t: _client.verified[t] for t in tickers if t in _client.verified}
        return confirmed or None, False


def local(tag):
    return tag.rsplit("}", 1)[-1]


def text(node, path):
    """네임스페이스와 상관없이 path(태그 이름을 / 로 이은 것)의 글자를 찾는다."""
    for part in path.split("/"):
        node = next((c for c in node if local(c.tag) == part), None) if node is not None else None
    return (node.text or "").strip() if node is not None else ""


def children(node, name):
    return [c for c in node.iter() if local(c.tag) == name]


def fnum(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def recent(cik):
    """회사(또는 운용사)의 최근 공시를 줄 단위로."""
    rec = get(f"{SUBMISSIONS}CIK{int(cik):010d}.json").json()["filings"]["recent"]
    keys = ("form", "filingDate", "reportDate", "accessionNumber", "primaryDocument", "items")
    return [dict(zip(keys, row)) for row in zip(*(rec.get(k) or [""] * len(rec["form"]) for k in keys))]


def total_value(rows):
    """An unpriced transaction makes the combined dollar amount unknown."""
    value = 0
    for row in rows:
        if row.get("value") is None:
            return None
        value += row["value"]
    return value


def parse_form4(cik, filing, *, content=None, verify=False):
    """Form 4 한 건에서 보통주 거래를 읽는다."""
    doc = filing["primaryDocument"].split("/")[-1]      # 화면용 변환 경로(xslF345X06/)를 떼면 원본 XML이다
    acc = filing["accessionNumber"].replace("-", "")
    if content is None:
        content = get(f"{ARCHIVE}/{int(cik)}/{acc}/{doc}").content
    root = ET.fromstring(content)
    if verify and (text(root, "documentType") != "4" or int(text(root, "issuer/issuerCik")) != int(cik)
                   or len(children(root, "reportingOwnerId")) != 1):
        raise ValueError("Form 4 발행사·신고자 확인 필요")
    rel = next(iter(children(root, "reportingOwnerRelationship")), None)
    role = (text(rel, "officerTitle") if rel is not None and text(rel, "isOfficer") in ("1", "true") else "") or \
           ("이사" if rel is not None and text(rel, "isDirector") in ("1", "true") else "") or \
           ("10% 이상 주주" if rel is not None and text(rel, "isTenPercentOwner") in ("1", "true") else "") or "기타"
    owner = text(next(iter(children(root, "reportingOwnerId")), None), "rptOwnerName").title()
    planned = text(root, "aff10b5One") in ("1", "true")
    rows = []
    for t in children(root, "nonDerivativeTransaction"):
        code = text(t, "transactionCoding/transactionCode")
        shares, price = fnum(text(t, "transactionAmounts/transactionShares/value")), fnum(text(t, "transactionAmounts/transactionPricePerShare/value"))
        if code not in ("P", "S"):     # 매수(P)·매도만 남긴다(주식 보상, 옵션 행사, 증여 등은 뺀다)
            continue
        if shares is None or shares <= 0 or not math.isfinite(shares):
            raise ValueError("Form 4 주식 수 확인 필요")
        date = dt.date.fromisoformat(text(t, "transactionDate/value")).isoformat()
        rows.append({"date": date, "filed": filing["filingDate"], "owner": owner, "role": role,
                     "code": code, "kind": CODES.get(code, code), "shares": shares, "price": price,
                     "value": shares * price if price and math.isfinite(price) and price > 0 else None,
                     "after": fnum(text(t, "postTransactionAmounts/sharesOwnedFollowingTransaction/value")),
                     "planned": planned, "acc": filing["accessionNumber"]})
    # 하루에 여러 가격으로 나눠 체결된 거래는 한 건으로 합친다
    merged = {}
    for r in rows:
        m = merged.setdefault((r["date"], r["code"]), {**r, "shares": 0, "value": 0})
        m["shares"] += r["shares"]
        m["value"] = total_value([m, r])
        m["after"] = r["after"]
    for m in merged.values():
        m["price"] = round(m["value"] / m["shares"], 2) if m["value"] else None
        m["value"] = round(m["value"]) if m["value"] is not None else None
    return list(merged.values())


def company(ticker, cik, old, today):
    """한 종목의 최근 공시와 내부자 매매."""
    rows = recent(cik)
    since_filings = (today - dt.timedelta(days=90)).isoformat()
    since_insider = (today - dt.timedelta(days=180)).isoformat()
    filings = []
    for f in rows:
        if f["form"] in FORMS and f["filingDate"] >= since_filings and len(filings) < 10:
            items = [ITEMS[i.strip()] for i in (f.get("items") or "").split(",") if i.strip() in ITEMS]
            filings.append({"date": f["filingDate"], "form": f["form"], "label": FORMS[f["form"]], "items": items,
                            "acc": f["accessionNumber"],
                            "url": f"{ARCHIVE}/{int(cik)}/{f['accessionNumber'].replace('-', '')}/{f['primaryDocument']}"})
    known = {}
    for r in (old or {}).get("insider", []):
        known.setdefault(r["acc"], []).append(r)
    seen = set((old or {}).get("form4_seen", []))
    insider, form4_seen = [], []
    forms = [x for x in rows if x["form"] == "4" and x["filingDate"] >= since_insider]
    for f in forms[:60]:
        acc = f["accessionNumber"]
        form4_seen.append(acc)
        if acc in seen:                       # 이미 읽은 문서는 다시 받지 않는다
            insider.extend({**r, "kind": CODES[r["code"]]} for r in known.get(acc, []))
            continue
        try:
            insider += parse_form4(cik, f)
        except Exception as exc:
            print(f"[참고] Form 4 {ticker} {acc}: {exc}", file=sys.stderr)
            form4_seen.pop()
    insider.sort(key=lambda r: (r["date"], r["acc"]), reverse=True)
    window = (today - dt.timedelta(days=90)).isoformat()
    buys = [r for r in insider if r["code"] == "P" and r["date"] >= window]
    sells = [r for r in insider if r["code"] == "S" and r["date"] >= window]
    summary = {"buy_count": len(buys), "buy_value": total_value(buys),
               "sell_count": len(sells), "sell_value": total_value(sells),
               "sell_planned": sum(1 for r in sells if r["planned"])}
    has_amendment = any(f["form"] == "4/A" and f["filingDate"] >= since_filings for f in rows)
    return {"cik": int(cik), "filings": filings, "insider": insider, "form4_seen": form4_seen,
            "form4_amended": has_amendment,
            "form4_total": len(forms), "form4_missing": len(forms) - len(form4_seen), "summary": summary}


def clusters(insider, today, days=30, people=3):
    """내부자 클러스터: days 일 안에 서로 다른 내부자 people 명 이상이 같은 방향(매수(P) 또는 계획 아닌 매도)으로
    거래한 구간. 구간이 겹치면 하나로 잇는다. 최근 days 일 안에 끝난 구간은 '진행 중'으로 표시한다."""
    D = dt.date.fromisoformat
    out = {}
    for side, keep in (("buy", lambda r: r["code"] == "P"), ("sell", lambda r: r["code"] == "S" and not r.get("planned"))):
        trades = sorted((r for r in insider if keep(r) and r.get("date")), key=lambda r: r["date"])
        eps = []
        for i, r in enumerate(trades):
            win = [x for x in trades[:i + 1] if (D(r["date"]) - D(x["date"])).days <= days]
            if len({x["owner"] for x in win}) < people:
                continue
            if eps and win[0]["date"] <= eps[-1]["end"]:
                eps[-1]["end"] = r["date"]
                eps[-1]["rows"] += [x for x in win if x not in eps[-1]["rows"]]
            else:
                eps.append({"start": win[0]["date"], "end": r["date"], "rows": list(win)})
        res = []
        for e in reversed(eps):          # 최근 구간부터
            who = {}
            for x in e["rows"]:
                w = who.setdefault(x["owner"], {"owner": x["owner"], "role": x["role"], "value": 0, "shares": 0})
                w["value"] = total_value([w, x])
                w["shares"] += x["shares"] or 0
            res.append({"start": e["start"], "end": e["end"], "people": len(who), "trades": len(e["rows"]),
                        "value": total_value(who.values()),
                        "owners": sorted(who.values(), key=lambda w: -(w["value"] or 0)),
                        "active": (today - D(e["end"])).days <= days,
                        "key": f"{side}:{e['start']}"})
        out[side] = res
    return out


def filing_url(cik, filing):
    acc = filing["accessionNumber"]
    return f"{ARCHIVE}/{int(cik)}/{acc.replace('-', '')}/{acc}.txt"


def parse_13f(cik, filing):
    """Read one information table. Option and principal-amount lines are outside this view."""
    base = filing_url(cik, filing).rsplit("/", 1)[0]
    amendment = ""
    if filing["form"] == "13F-HR/A":
        # SEC's submissions feed marks an amendment but does not specify how it changes the report.
        doc = (filing.get("primaryDocument") or "primary_doc.xml").split("/")[-1]
        cover = ET.fromstring(get(f"{base}/{doc}").content)
        kinds = {(n.text or "").strip().upper() for n in children(cover, "amendmentType")}
        if kinds not in ({"RESTATEMENT"}, {"NEW HOLDINGS"}):
            raise ValueError("13F 정정 유형 확인 필요")
        amendment = kinds.pop()
    files = get(f"{base}/index.json").json()["directory"]["item"]
    names = [f["name"] for f in files if f["name"].lower().endswith(".xml") and "primary_doc" not in f["name"].lower()]
    if len(names) != 1:
        raise ValueError("13F 보유 종목 표 확인 필요")
    root = ET.fromstring(get(f"{base}/{names[0]}").content)
    table = children(root, "infoTable")
    if not table:
        raise ValueError("13F 보유 종목 표 비어 있음")
    rows = []
    for row in table:
        if text(row, "putCall") or text(row, "shrsOrPrnAmt/sshPrnamtType").upper() == "PRN":
            continue
        issuer = text(row, "nameOfIssuer").upper()
        value, shares = fnum(text(row, "value")), fnum(text(row, "shrsOrPrnAmt/sshPrnamt"))
        if not issuer or value is None or shares is None or min(value, shares) < 0 or not math.isfinite(value + shares):
            raise ValueError("13F 보유 수량 또는 금액 오류")
        key = text(row, "cusip").upper()[:6] or issuer
        rows.append({"key": key, "issuer": issuer, "value": value, "shares": shares})
    return amendment, rows


def report_13f(cik, filings):
    """One calendar quarter, in SEC filing order. A restatement replaces all earlier rows."""
    rows, sources = [], []
    for filing in filings:
        kind, additions = parse_13f(cik, filing)
        if kind == "NEW HOLDINGS":
            if not sources:
                raise ValueError("13F 추가분의 기준 보고서 누락")
            rows.extend(additions)
        elif kind == "RESTATEMENT" or not sources:
            rows = additions
        else:
            raise ValueError("13F 동일 분기 원본 중복")
        sources.append({"acc": filing["accessionNumber"], "filed": filing["filingDate"],
                        "period": filing["reportDate"], "kind": kind, "url": filing_url(cik, filing)})
    holdings = {}
    for row in rows:
        key = row["key"]
        h = holdings.setdefault(key, {**row, "value": 0, "shares": 0})
        h["value"] += row["value"]
        h["shares"] += row["shares"]
    # Legacy estimate only. Make the possible scaling exceptional and visible.
    prices = [h["value"] / h["shares"] for h in holdings.values() if h["shares"] > 0]
    estimated = bool(prices and median(prices) < 1)
    if estimated:
        for h in holdings.values():
            h["value"] *= 1000
    return {**sources[-1], "sources": sources, "estimated_unit": estimated,
            "total": sum(h["value"] for h in holdings.values()), "holdings": holdings}


def manager(cfg, old, watch_names):
    """Select two consecutive reporting periods, including amendments to the prior quarter."""
    by_period = {}
    for f in recent(cfg["cik"]):
        if f["form"] in ("13F-HR", "13F-HR/A"):
            end = dt.date.fromisoformat(f["reportDate"])
            by_period.setdefault(end, {})[f["accessionNumber"]] = f
    dates = sorted(by_period, reverse=True)[:2]
    if not dates:
        raise ValueError("13F 공시가 없습니다")
    periods = [sorted(by_period[d].values(), key=lambda r: (r["filingDate"], r["accessionNumber"])) for d in dates]
    signature = [f["accessionNumber"] for group in periods for f in group]
    if old and old.get("cik") == int(cfg["cik"]):
        expected = {r["acc"] for r in old.get("report_sources", []) if r["period"] >= dates[-1].isoformat()}
        if old["period"] > dates[0].isoformat() or not expected.issubset(signature):
            raise ValueError("13F 이전 보고서 또는 정정 내역 누락")
    if (old and old.get("cik") == int(cfg["cik"]) and old.get("reports") == signature
            and old.get("watch_keys") == sorted(watch_names)
            and not old.get("comparison_missing")):
        return {**old, "stale": False}
    now = report_13f(cfg["cik"], periods[0])
    previous = None
    if len(dates) == 2 and 80 <= (dates[0] - dates[1]).days <= 100:
        try:
            previous = report_13f(cfg["cik"], periods[1])
        except Exception as exc:
            print(f"[참고] 13F 이전 분기 {cfg['name']}: {exc}", file=sys.stderr)
    before = previous["holdings"] if previous else {}

    def describe(h):
        prev = before.get(h["key"])
        if not before:
            change = None
        elif prev is None:
            change = "새로 보고"
        elif not prev["shares"]:
            change = None
        elif h["shares"] > prev["shares"] * 1.01:
            grew = (h["shares"] / prev["shares"] - 1) * 100
            change = f"수량 +{grew:.0f}%" if grew < 1000 else "수량 증가 (10배 이상)"
        elif h["shares"] < prev["shares"] * 0.99:
            change = f"수량 −{(1 - h['shares'] / prev['shares']) * 100:.0f}%"
        else:
            change = "그대로"
        return {"issuer": h["issuer"].title(), "value": h["value"], "weight_pct": round(h["value"] / now["total"] * 100, 1) if now["total"] else None,
                "change": change}
    ranked = sorted(now["holdings"].values(), key=lambda h: h["value"], reverse=True)
    watch = []
    same = lambda issuer, key: match_key(issuer) == key or issuer.startswith(key + " ")
    for ticker, (label, key) in watch_names.items():
        if not key:
            continue
        hit = next((h for h in ranked if same(h["issuer"], key)), None)
        gone = hit is None and any(same(h["issuer"], key) for h in before.values())
        if hit:
            watch.append({"ticker": ticker, "name": label, **describe(hit)})
        elif gone:
            watch.append({"ticker": ticker, "name": label, "value": 0, "weight_pct": 0, "change": "이번 분기 미확인"})
    sold = [h["issuer"].title() for k, h in sorted(before.items(), key=lambda kv: kv[1]["value"], reverse=True) if k not in now["holdings"]][:5]
    return {"name": cfg["name"], "who": cfg.get("who"), "cik": int(cfg["cik"]), "acc": now["acc"], "period": now["period"], "filed": now["filed"],
            "total": now["total"], "count": len(ranked), "top": [describe(h) for h in ranked[:10]], "watch": watch, "sold": sold,
            "watch_keys": sorted(watch_names), "url": now["url"], "reports": signature,
            "estimated_unit": now["estimated_unit"], "comparison_missing": not previous,
            "report_sources": now["sources"] + (previous["sources"] if previous else [])}


GENERIC = {"CORP", "CORPORATION", "INC", "LTD", "LIMITED", "GROUP", "TECHNOLOGIES", "CO", "PLC", "NV", "HOLDINGS", "COM"}


def match_key(title):
    """13F의 회사 이름과 맞춰 볼 앞부분. 둘째 단어가 흔한 말(Corp, Inc 등)이면 첫 단어만 쓴다."""
    words = "".join(ch for ch in (title or "").upper() if ch.isalnum() or ch.isspace()).split()
    if not words:
        return ""
    return " ".join(words[:2]) if len(words) > 1 and words[1] not in GENERIC else words[0]


def with_clusters(companies, config, today):
    """종목마다 내부자 클러스터를 붙인다(받아 둔 거래로 매번 다시 계산, 기준값은 설정 sec.cluster)."""
    rule = (config.get("sec") or {}).get("cluster") or {}
    days, people = int(rule.get("days", 30)), int(rule.get("people", 3))
    companies = {t: dict(c) for t, c in companies.items()}
    for c in companies.values():
        c["clusters"] = clusters(c.get("insider") or [], today, days, people)
        c["cluster_rule"] = {"days": days, "people": people}
    return companies


def previous_manager(manager, tickers):
    return {**manager, "stale": True,
            "watch": [entry for entry in manager.get("watch", []) if entry["ticker"] in tickers]}


def build(config, prev, today, warn):
    """하루 한 번 SEC 데이터를 모은다. prev 는 이전 결과의 'sec' 부분."""
    prev = prev or {}
    us = [e["ticker"] for e in config["watchlist"].get("us", [])]
    known = set(prev.get("companies") or {}) | set(prev.get("not_on_sec") or [])
    on_sec = sorted(t for t in us if t not in set(prev.get("not_on_sec") or []))
    configured = {int(m["cik"]): m for m in config.get("sec", {}).get("managers", [])}
    old_managers = {m["cik"]: m for m in prev.get("managers", []) if m["cik"] in configured}
    managers_ok = (old_managers.keys() == configured.keys() and len(old_managers) == len(prev.get("managers", []))
                   and all(not m.get("stale") and m.get("reports") and m.get("watch_keys") == on_sec
                           for m in old_managers.values()))
    if (prev.get("fetched") == today.isoformat() and not prev.get("stale") and managers_ok
            and all(t in known and not (prev.get("companies") or {}).get(t, {}).get("stale") for t in us)):
        # 오늘 이미 받았고 새로 추가된 종목이 없다. 목록에서 뺀 종목만 지운다
        return {**prev, "companies": with_clusters({t: c for t, c in (prev.get("companies") or {}).items() if t in us}, config, today)}
    ciks, complete = watch_directory(us, warn, "SEC 종목 목록")
    if ciks is None:
        return {**prev, "stale": True,
                "companies": {t: c for t, c in (prev.get("companies") or {}).items() if t in us},
                "managers": [previous_manager(m, us) for m in old_managers.values()],
                "manager_gaps": [cfg["name"] for cik, cfg in configured.items() if cik not in old_managers]}
    companies, watch_names, not_on_sec = {}, {}, []
    for entry in config["watchlist"].get("us", []):
        ticker = entry["ticker"]
        if ticker not in ciks:
            if complete:
                not_on_sec.append(ticker)
            elif old := (prev.get("companies") or {}).get(ticker):
                companies[ticker] = {**old, "stale": True}
            continue
        cik, title = ciks[ticker]
        watch_names[ticker] = (entry["name"], match_key(title))
        prior = (prev.get("companies") or {}).get(ticker) or {}
        if prior.get("cik") != int(cik):
            prior = {}
        try:
            if prior and prev.get("fetched") == today.isoformat() and not prev.get("stale") and not prior.get("stale"):
                companies[ticker] = prior
            else:
                companies[ticker] = company(ticker, cik, prior, today)
        except Exception as exc:
            warn(f"SEC 공시 {ticker}", exc)
            if prior:
                companies[ticker] = {**prior, "stale": True}
    managers = []
    gaps = []
    for cfg in configured.values():
        try:
            if not complete:
                raise ValueError("일부 관심 기업의 SEC 번호 확인 대기")
            managers.append(manager(cfg, old_managers.get(int(cfg["cik"])), watch_names))
        except Exception as exc:
            warn(f"13F {cfg['name']}", exc)
            if int(cfg["cik"]) in old_managers:
                managers.append(previous_manager(old_managers[int(cfg["cik"])], us))
            else:
                gaps.append(cfg["name"])
    return {"fetched": today.isoformat(), "source": "SEC EDGAR", "companies": with_clusters(companies, config, today), "managers": managers, "manager_gaps": gaps, "not_on_sec": not_on_sec}
