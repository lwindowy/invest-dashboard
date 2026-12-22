"""US equity trading dates for the live ledger (New York local time).

Standard holidays and full-day closures from 2014. Early closes are
sessions, but we still wait until 17:00 local time for end-of-day files.
Future extraordinary closures require adding a date to SPECIAL.
"""

from datetime import date, timedelta
from functools import lru_cache

from dateutil.easter import easter

DAY = timedelta(days=1)
SPECIAL = {date(2018, 12, 5), date(2025, 1, 9)}


def observed(day):
    if day.weekday() == 5:
        return day - DAY
    return day + DAY if day.weekday() == 6 else day


@lru_cache(maxsize=64)
def holidays(year):
    def nth(month, weekday, n):
        start = date(year, month, 1)
        return start + DAY * ((weekday - start.weekday()) % 7 + (n - 1) * 7)

    new_year = date(year, 1, 1)
    may = date(year, 5, 31)
    dates = {
        # If January 1 falls on a Saturday, the previous Friday trades.
        new_year + DAY if new_year.weekday() == 6 else new_year,
        nth(1, 0, 3),
        nth(2, 0, 3),
        easter(year) - 2 * DAY,
        may - may.weekday() * DAY,
        observed(date(year, 7, 4)),
        nth(9, 0, 1),
        nth(11, 3, 4),
        observed(date(year, 12, 25)),
    }
    if year >= 2022:
        dates.add(observed(date(year, 6, 19)))
    return frozenset(dates)


def trading(day):
    return day.weekday() < 5 and day not in SPECIAL and day not in holidays(day.year)


def session(day, step=1):
    if step not in (-1, 1):
        raise ValueError("invalid search direction")
    while not trading(day):
        day += DAY * step
    return day


def closed(local):
    return session(local.date() - DAY * (local.hour < 17), -1)


@lru_cache(maxsize=512)
def next_date(after):
    return str(session(date.fromisoformat(after) + DAY))


@lru_cache(maxsize=512)
def between(older, newer):
    """Sessions strictly between observations, excluding both endpoints."""
    start = date.fromisoformat(older)
    end = date.fromisoformat(newer)
    if end < start:
        raise ValueError("reversed session interval")
    if (end - start).days > 366 * 20:
        raise ValueError("ledger gap outside calendar coverage")
    return tuple(str(start + DAY * i) for i in range(1, (end - start).days) if trading(start + DAY * i))
