"""One issuer per basket. Unavailable capitalization cannot count as zero weight."""
import math


def members(tickers, classes):
    tickers = list(dict.fromkeys(tickers))
    excluded = set()
    for group in classes:
        present = [symbol for symbol in group if symbol in tickers]
        excluded.update(present[1:])
    return [t for t in tickers if t not in excluded]


def finite(n):
    return type(n) in (float, int) and math.isfinite(n)


def calculate(name, tickers, infos, fx):
    caps, included = [], []
    for symbol in tickers:
        quote = infos.get(symbol) or {}
        cap = quote.get("marketCap")
        if not finite(cap) or cap <= 0:
            continue
        currency = quote.get("currency")
        if currency == "KRW" and finite(fx) and fx > 0:
            cap /= fx
        elif currency != "USD":
            continue
        if not finite(cap) or cap <= 0:
            continue
        caps.append(cap)
        pe = quote.get("forwardPE")
        # Negative EPS contributes a loss. A missing or zero multiple has no usable EPS.
        if finite(pe) and pe:
            included.append((cap, cap / pe))

    total, known = len(tickers), len(caps)
    result = dict(name=name, value=None, used=len(included), total=total, tickers=tickers,
                  known=known, coverage_pct=None)
    if not total:
        result["reason"] = "구성 목록 미확인"
    elif known != total:
        result["reason"] = f"이번 시가총액·통화 확인 {known}/{total}곳"
    else:
        cap = sum(c for c, _ in included)
        earnings = sum(e for _, e in included)
        proportion = cap / sum(caps)
        result["coverage_pct"] = round(100 * proportion, 2) if finite(proportion) else None
        if not finite(proportion) or proportion < 0.8:
            result["reason"] = "예상 이익을 확인한 시가총액 비중 80% 미만"
        elif not finite(earnings) or earnings <= 0:
            result["reason"] = "예상 순이익 합계가 양수가 아님"
        else:
            value = round(cap / earnings, 2)
            if finite(value) and value > 0:
                result["value"] = value
            else:
                result["reason"] = "계산 결과 확인 필요"
    return result
