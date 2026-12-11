"""Runs of consecutive days with at least one play, and the busiest moment.

A pause day (the server was down) never breaks a run, and counts in it only when it
qualifies on its own, like any other day.
"""
from collections.abc import Collection, Iterable, Mapping
from datetime import date, timedelta

_ONE_DAY = timedelta(days=1)
_NO_PAUSE: frozenset[date] = frozenset()


def most_played[K](counts: Mapping[K, int]) -> K:
    """The key with the most plays. The earliest stays on a tie: equalling is not beating."""
    return min(counts, key=lambda key: (-counts[key], key))


def current_streak(days: Iterable[date], today: date, paused: Collection[date] = _NO_PAUSE) -> int:
    """Days in a row up to ``today``, or up to yesterday while today can still extend them."""
    played = set(days)
    day = today if today in played else today - _ONE_DAY
    run = 0
    while day in played or day in paused:
        if day in played:
            run += 1
        day -= _ONE_DAY
    return run


def _follows(previous: date, day: date, paused: Collection[date]) -> bool:
    """Whether ``day`` comes right after ``previous`` once the pause days between them are skipped."""
    gap = (day - previous).days - 1
    return gap <= len(paused) and all(previous + timedelta(days=n) in paused for n in range(1, gap + 1))


def longest_streak(days: Iterable[date], paused: Collection[date] = _NO_PAUSE) -> int:
    """The longest run of days in a row, whenever it happened."""
    longest = run = 0
    previous = None
    for day in sorted(set(days)):
        run = run + 1 if previous is not None and _follows(previous, day, paused) else 1
        longest = max(longest, run)
        previous = day
    return longest
