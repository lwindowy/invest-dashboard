"""Protect previously published history even if an upstream request returns HTTP 200."""
import argparse
import datetime as dt
import json
import math
from pathlib import Path


def load_dashboard(path):
    """A missing or truncated --prev is never permission to start over."""
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or not isinstance(obj.get("generated_at"), str):
        raise ValueError(f"{path.name} 갱신 시각 없음")
    dt.datetime.fromisoformat(obj["generated_at"])
    for name in ("series", "stocks", "watchlist"):
        if not isinstance(obj.get(name), dict) or not obj[name]:
            raise ValueError(f"{path.name} {name} 자료 없음")
    if not isinstance(obj.get("valuation", {}).get("history"), dict):
        raise ValueError(f"{path.name} 포워드 PER 이력 확인 필요")
    if not isinstance(obj.get("weeklyAudit", {}), dict):
        raise ValueError(f"{path.name} 주간 이력 확인 필요")
    return obj


def reuse_charts(series, history, previous):
    """Reuse only intact history matching the last observation, never a different release."""
    if not isinstance(previous, dict):
        return
    for key, item in series.items():
        if not item.get("stale") or key in history or item.get("value") is None:
            continue
        old = previous.get(key)
        if not isinstance(old, dict):
            continue
        dates, values = old.get("dates"), old.get("values")
        if not isinstance(dates, list) or not isinstance(values, list) or len(dates) != len(values) or len(dates) < 2:
            continue
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
            continue
        try:
            ordered = [dt.date.fromisoformat(d) for d in dates]
        except (TypeError, ValueError):
            continue
        if dates[-1] != item.get("asof") or ordered != sorted(set(ordered)):
            continue
        if not math.isclose(values[-1], item["value"], rel_tol=0, abs_tol=0.5 * 10**-item.get("decimals", 4)):
            continue
        history[key] = dict(dates=dates, values=values)
        item["chart"] = True


def verify_history(before, after):
    """Check append-only weekly evidence and the daily rolling PER series."""
    for basket, points in before.get("valuation", {}).get("history", {}).items():
        current = after["valuation"]["history"].get(basket, [])
        unique = dict(current)
        # The collector keeps at most 2,000 dates per basket.
        retained = set(sorted(set(dict(points)) | set(unique))[-2000:])
        if len(current) != len(unique) or any(unique.get(d) != v for d, v in points if d in retained):
            raise ValueError(f"{basket} 포워드 PER 이력 누락 또는 변경")
    prior, study = before.get("signalStudy", {}), after.get("signalStudy", {})
    for date, batch in prior.get("days", {}).items():
        current = study.get("days", {}).get(date)
        if not current or date != study.get("asOf") and current != batch:
            raise ValueError(f"{date} 신호 비교 심사 기록 변경")
        if batch["complete"]:
            if not current["complete"] or len(batch["eligible"]) != len(current["eligible"]):
                raise ValueError(f"{date} 신호 비교 대상 변경")
            for old, new in zip(batch["eligible"], current["eligible"]):
                if any(new.get(k) != v for k, v in old.items()):
                    raise ValueError(f"{date} 기존 비교 근거 변경")
    for acc, outcome in prior.get("outcomes", {}).items():
        if study.get("outcomes", {}).get(acc) != outcome:
            raise ValueError(f"{acc} 최초 후속 매출 변경")
    log = after["weeklyAudit"]
    for week, old in before.get("weeklyAudit", {}).items():
        slot = log.get(week)
        if slot is None or not set(old.get("days", [])) <= set(slot.get("days", [])):
            raise ValueError(f"{week} 관측일 누락")
        if not set(old.get("incomplete", [])) <= set(slot.get("days", [])) | set(slot.get("incomplete", [])):
            raise ValueError(f"{week} 미완료 기록 누락")
        for date in old.get("days", []):
            if date in old.get("batches", {}) and old["batches"][date] != slot.get("batches", {}).get(date):
                raise ValueError(f"{date} 정상 심사 집계 변경")
        if any(p not in slot.get("picks", []) for p in old.get("picks", [])):
            raise ValueError(f"{week} 최초 승인 기록 변경")
    for week, slot in log.items():
        picks = slot.get("picks", [])
        if len(picks) > 3 or len({p["ticker"] for p in picks}) != len(picks):
            raise ValueError(f"{week} 주간 승인 상한 또는 중복 확인 필요")


def verify_output(folder, previous):
    data = load_dashboard(folder / "dashboard.json")
    verify_history(previous, data)
    history = json.loads((folder / "history.json").read_text(encoding="utf-8"))
    if any(row.get("chart") and key not in history for key, row in data["series"].items()):
        raise ValueError("차트 자료 누락")
    for market, rows in data["watchlist"].items():
        if len(rows) != len({s["ticker"] for s in rows}):
            raise ValueError(f"{market} 관심 종목 중복")
    if not data.get("replay", {}).get("counts"):
        raise ValueError("주간 후처리 결과 누락")
    print(f"갱신 검사 통과 · 주간 이력 {len(data['weeklyAudit'])}주 · 차트 {len(history)}개")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=Path("site/data"))
    parser.add_argument("--prev", type=Path)
    args = parser.parse_args()
    verify_output(args.folder, load_dashboard(args.prev) if args.prev else {})
