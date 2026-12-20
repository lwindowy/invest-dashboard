"""Replay against the independent historical audit, without writing dashboard history.

PYTHONPATH=scripts python tests/verify_capture.py --compact base.cash.parquet --audit research-coverage.csv
"""
import argparse
import csv
import datetime as dt
from itertools import groupby
from pathlib import Path

import emerging
import industry_history
import inflection_replay as replay
import refresh_check


def verify(compact, audit):
    rows = (r for r in replay.observations(replay.filings(compact)) if replay.START <= r["filed"] <= replay.END)
    logs = {}
    for stamp, items in groupby(rows, key=lambda r: r["filed"]):
        # Use the accession as a unique lookup key. Historical ticker changes are irrelevant here.
        batch = [dict(r, t=r["acc"], end=str(r["end"])) for r in items]
        logs = industry_history.capture(logs, batch, {r["t"]: r for r in batch}, stamp)
    with audit.open(encoding="utf-8-sig", newline="") as stream:
        records = list(csv.DictReader(stream))
    cutoff = replay.END - dt.timedelta(days=365*3+150+11)
    eligible = {c for c, r in logs["firstLook"].items() if r["end"] <= str(cutoff)}
    if not eligible or {x["CIK"] for x in records} != eligible or len(eligible) != len(records):
        raise ValueError("첫 비교 기업의 범위가 다릅니다.")
    groups = {k: {c: v for c, v in g.items() if c in eligible} for k, g in logs.items()}
    refresh_check.verify_capture(dict(groups, asOf=str(replay.END)), str(replay.END))
    for r in records:
        cik = r["CIK"]
        start = groups["firstLook"][cik]
        revisit = groups["firstReturn"].get(cik)
        later = groups["firstDetection"].get(cik, {})
        after = groups["thirdYear"].get(cik, {})
        outcome = "미확인"
        if after:
            outcome = "충족" if after["sales"] >= 2*start["sales"] and after["op"] > 0 else "미달"
        if (start["acc"] not in r["첫 공시"] or start["day"] != r["첫 공시일"] or start["end"] != r["첫 결산일"]
                or start["growth"] != bool(int(r["기존 성장 충족(1)"]))
                or emerging.LABELS.get(start["signal"], "") != r["초기 변화"]
                or bool(revisit) != bool(int(r["양쪽 미포착 후 365일 내 공시 수"] or 0))
                or later.get("day", "") != r["365일 내 첫 신호일"] or later.get("acc", "") not in r["후속 신호 공시"]
                or after.get("day", "") != r["3년 뒤 공시일"] or after.get("acc", "") not in r["3년 뒤 공시"]
                or after.get("end", "") != r["3년 뒤 결산일"] or outcome != r["매출 2배와 영업흑자"]):
            raise ValueError(f"{cik} 첫 관찰 또는 후속 실적 확인 필요")
    return {k: len(v) for k, v in groups.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compact", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    args = parser.parse_args()
    print(verify(args.compact, args.audit))
