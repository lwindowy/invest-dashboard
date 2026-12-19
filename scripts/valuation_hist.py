"""밸류에이션 5년 위치: 지금 P/E, EV/EBITDA, P/S, FCF 수익률이 지난 5년 분포에서 몇 %인지 (AI 아님).

- 주가: Yahoo 주간 종가(주식 분할 반영). 이익·현금흐름: SEC 분기 값의 최근 4개 분기 합계.
- 주마다 '그날 이미 공시됐을 분기'까지만 쓴다: 분기가 끝나고 45일 뒤부터 그 분기 숫자를 쓴다(10-Q 제출 기한 근사, 대시보드가 정한 값).
- 시가총액 = 주가 × 그 분기 말 발행주식 수(없으면 희석 주식 수, 그래도 없으면 직전 한 분기만 참고). EV = 시가총액 − 순현금.
- 분모가 0 이하이거나 분기 말에서 180일이 지난 주는 건너뛴다. 최근 주에 값이 없으면 과거 값을 현재로 간주하지 않는다.
- 퍼센타일 = 지난 5년의 주간 값 중 지금보다 낮거나 같은 값의 비율.
  P/E·EV/EBITDA·P/S는 높을수록 비싸고, FCF 수익률은 높을수록 싸다.
"""
import bisect
import datetime as dt
from statistics import median

from financials import four_quarters

LAG_DAYS = 45
YEARS = 5
MIN_POINTS = 100   # 약 2년. 이보다 적으면 분포라고 보기 어려워 퍼센타일을 내지 않는다

METRICS = [
    ("pe", "P/E", "시가총액 ÷ 최근 4분기 순이익", True),
    ("ev_ebitda", "EV/EBITDA", "(시가총액 − 순현금) ÷ 최근 4분기 (영업이익 + 감가상각비)", True),
    ("ps", "P/S", "시가총액 ÷ 최근 4분기 매출", True),
    ("fcf_yield", "FCF 수익률", "최근 4분기 FCF ÷ 시가총액 × 100", False),
]


def ttm_rows(quarterly):
    """분기 표 → 분기 말마다 최근 4개 분기 합계와 그 분기 말 재무상태."""
    out = []
    for i in range(3, len(quarterly)):
        w = quarterly[i - 3:i + 1]
        if not four_quarters(w):
            continue
        def total(k):
            vals = [q.get(k) for q in w]
            return sum(vals) if all(v is not None for v in vals) else None
        q = w[-1]
        ebitda = total("op_income") + total("dna") if total("op_income") is not None and total("dna") is not None else None
        out.append({"end": q["end"], "net_income": total("net_income"), "revenue": total("revenue"), "fcf": total("fcf"),
                     "ebitda": ebitda, "net_cash": q.get("net_cash"), "shares": q.get("shares_out") or q.get("shares_diluted")})
    # 주식 수 공백이 두 분기 이상 이어지면 오래된 숫자로 시총을 추산하지 않는다.
    last = None
    for r in out:
        reported = r["shares"]
        if not reported and last and (dt.date.fromisoformat(r["end"]) - dt.date.fromisoformat(last[0])).days <= 100:
            r["shares"] = last[1]
        last = (r["end"], reported)
    return out


def build(fin, price_weekly, today):
    if not fin or not price_weekly or fin.get("currency") not in (None, "USD"):
        return None
    rows = ttm_rows(fin.get("quarterly") or [])
    if not rows:
        return None
    avail = [(dt.date.fromisoformat(r["end"]) + dt.timedelta(days=LAG_DAYS)).isoformat() for r in rows]
    quarters = [q["end"] for q in fin.get("quarterly") or []]
    floor = (today - dt.timedelta(days=365 * YEARS + 7)).isoformat()
    series = {k: [] for k, *_ in METRICS}
    prices = sorted((d, p) for d, p in price_weekly if floor <= d <= today.isoformat())
    last_day = prices[-1][0] if prices else None
    for d, price in prices:
        if price is None or price <= 0:
            continue
        i = bisect.bisect_right(avail, d) - 1
        if i < 0:
            continue
        r = rows[i]
        date = dt.date.fromisoformat(d)
        if (date - dt.date.fromisoformat(r["end"])).days > 180:
            continue
        # A later quarter with a gap invalidates the preceding TTM after the same publication lag.
        if quarters and bisect.bisect_right(quarters, (date - dt.timedelta(days=LAG_DAYS)).isoformat()) > bisect.bisect_right(quarters, r["end"]):
            continue
        if not r["shares"] or r["shares"] <= 0:
            continue
        cap = price * r["shares"]
        vals = {"pe": cap / r["net_income"] if r["net_income"] and r["net_income"] > 0 else None,
                "ev_ebitda": (cap - r["net_cash"]) / r["ebitda"] if r["ebitda"] and r["ebitda"] > 0 and r["net_cash"] is not None else None,
                "ps": cap / r["revenue"] if r["revenue"] and r["revenue"] > 0 else None,
                "fcf_yield": r["fcf"] / cap * 100 if r["fcf"] is not None and cap > 0 else None}
        for k, v in vals.items():
            if v is not None:
                series[k].append([d, round(v, 2)])
    out = {"note": __doc__.split("\n\n", 1)[1].strip(), "lag_days": LAG_DAYS, "years": YEARS, "metrics": []}
    for k, name, formula, high_is_expensive in METRICS:
        s = series[k]
        item = {"key": k, "name": name, "formula": formula, "high_is_expensive": high_is_expensive, "series": s, "points": len(s)}
        if last_day and (today - dt.date.fromisoformat(last_day)).days > 14:
            item.update({"current": None, "percentile": None, "why_missing": f"마지막 주간 주가가 {last_day} 기준으로 2주 넘게 지났습니다."})
        elif last_day and (not s or s[-1][0] != last_day):
            why = "마지막 주의 가격과 연결할 최근 4분기 재무 또는 양수 분모가 부족합니다."
            if k == "ev_ebitda" and rows[-1]["net_cash"] is None:
                why = "차입금이나 순현금이 확인되지 않아 최근 기업가치를 계산하지 않습니다."
            item.update({"current": None, "percentile": None, "why_missing": why})
        elif len(s) < MIN_POINTS:
            src = {"pe": "net_income", "ev_ebitda": "ebitda", "ps": "revenue", "fcf_yield": "fcf"}[k]
            recent = rows[-1].get(src)
            if recent is None:
                why = {"ebitda": "회사가 분기 감가상각비를 한 항목으로 적지 않아 EBITDA를 만들 수 없습니다(데이터 없음)",
                       "fcf": "분기 영업현금흐름·설비투자 값이 없어 FCF를 만들 수 없습니다(데이터 없음)"}.get(src, "분기 값이 없어 계산할 수 없습니다(데이터 없음)")
            elif recent <= 0 and k != "fcf_yield":
                why = "최근 4개 분기 " + {"net_income": "순이익이", "ebitda": "EBITDA가", "revenue": "매출이"}[src] + " 0 이하(적자)라 배수를 만들지 않습니다"
            else:
                why = "상장 기간이 짧거나 과거에 적자였던 기간이 길어 비교할 값이 2년치가 안 됩니다"
            item.update({"current": s[-1][1] if s else None, "asof": last_day, "percentile": None, "why_missing": why})
        else:
            vals = sorted(v for _, v in s)
            cur = s[-1][1]
            pct = round(bisect.bisect_right(vals, cur) / len(vals) * 100)
            item.update({"current": cur, "asof": s[-1][0], "percentile": pct, "min": vals[0], "median": round(median(vals), 3), "max": vals[-1],
                         "from": s[0][0]})
            cheap = (pct <= 20) if high_is_expensive else (pct >= 80)
            dear = (pct >= 80) if high_is_expensive else (pct <= 20)
            item["reading"] = "5년 중 싼 편" if cheap else "5년 중 비싼 편" if dear else "5년 중 중간"
        out["metrics"].append(item)
    return out
