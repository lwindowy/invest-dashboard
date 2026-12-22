"""Offline daily price cache for the validation. No tickers from today's listings."""

import argparse
import datetime as dt
import json
from pathlib import Path

from market_sessions import next_date
from market_sources import daily

DAILY_REV = "874025834cc17624ec8cd01e14ddb26b7b29ac78"
END = "2026-11-12"


def make(folder, output):
    import numpy as np

    files = sorted(p for p in Path(folder).glob("20??-??-??.json") if p.stem <= END)
    dates = []
    ids = {}
    close = np.zeros((25000, len(files)), dtype=np.float64)
    volume = np.zeros((25000, len(files)), dtype=np.float64)
    for path in files:
        day = dt.date.fromisoformat(path.stem)
        if day.weekday() > 4:
            continue
        data = json.loads(path.read_bytes())
        if data.get("resultsCount") == 0:
            continue
        rows = daily(data, day)
        i = len(dates)
        if dates and next_date(dates[-1]) != str(day):
            raise ValueError("expected trading day " + next_date(dates[-1]) + " before " + str(day))
        dates.append(str(day))
        for t, q in rows.items():
            index = ids.setdefault(t, len(ids))
            close[index, i], volume[index, i] = q["price"], q["dollars"]
    if not dates or dates[-1] != END:
        raise ValueError("incomplete price panel")
    print(len(ids), len(dates), dates[0], dates[-1])
    np.savez(
        output,
        dates=dates,
        symbols=list(ids),
        close=close[: len(ids), : len(dates)],
        dollars=volume[: len(ids), : len(dates)],
    )


class Market:
    def __init__(self, path):
        import numpy as np

        with np.load(path, allow_pickle=False) as data:
            self.days = data["dates"].tolist()
            self.close = dict(zip(data["symbols"].tolist(), data["close"]))
            self.amount = dict(zip(self.close.keys(), data["dollars"]))

    def at(self, i):
        return {
            t: dict(price=float(p[i]), dollars=float(self.amount[t][i]))
            for t, p in self.close.items()
            if p[i] > 0
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    make(**vars(parser.parse_args()))
