"""Trophy rules on a local day: each rule on both sides of midnight, in UTC and in Paris."""
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from services.portal.trophy_rules import Play
from services.portal.trophy_rules._player import Title
from services.watch_hours import spread_over_hours
from tests._trophy_rule_helpers import a_play, dropped, value_of

PARIS = ZoneInfo("Europe/Paris")


def _at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


def _rows(moments: list[datetime], make: Callable[..., Play] = a_play, **fields) -> list[Play]:
    """One play per moment, each on a title of its own."""
    return [make(moment, item_id=f"item-{n}", **fields) for n, moment in enumerate(moments)]


def _values(condition: str, rows: list[Play]) -> tuple[int, int]:
    """The value of a rule in UTC, then in Paris."""
    return value_of(condition, rows, UTC), value_of(condition, rows, PARIS)


# One local day in Paris, two in UTC: on each side of midnight UTC.
_ACROSS_UTC_MIDNIGHT = [_at(2026, 1, 15, 23, 10), _at(2026, 1, 16, 0, 10)]
# One day in UTC, two in Paris: on each side of midnight in Paris.
_ACROSS_PARIS_MIDNIGHT = [_at(2026, 1, 15, 22, 10), _at(2026, 1, 15, 23, 10)]


def _split(moments: list[datetime], before: int, after: int) -> list[datetime]:
    return [moments[0]] * before + [moments[1]] * after


@pytest.mark.parametrize(
    ("condition", "count", "fields"),
    [
        ("secret_indecisive", 10, {"make": dropped}),
        ("speed_runner", 5, {}),
        ("binge_session", 10, {"item_type": "Episode", "series_name": "Test Show"}),
    ],
)
def test_rules_counting_titles_in_a_day(condition, count, fields):
    half = count // 2
    rest = count - half
    together = _rows(_split(_ACROSS_UTC_MIDNIGHT, half, rest), **fields)
    assert _values(condition, together) == (0, 1)
    apart = _rows(_split(_ACROSS_PARIS_MIDNIGHT, half, rest), **fields)
    assert _values(condition, apart) == (1, 0)
    one_short = _rows(_split(_ACROSS_UTC_MIDNIGHT, half, rest - 1), **fields)
    assert _values(condition, one_short) == (0, 0)


@pytest.mark.parametrize(
    ("condition", "fields"),
    [
        ("speed_runner", {}),
        ("secret_indecisive", {}),
        ("binge_session", {"item_type": "Episode", "series_name": "Test Show"}),
    ],
)
def test_the_same_title_again_counts_once(condition, fields):
    make = dropped if condition == "secret_indecisive" else a_play
    rows = [make(_at(2026, 1, 15, 12, minute), **fields) for minute in range(12)]
    assert _values(condition, rows) == (0, 0)


def test_rules_with_tiers_count_every_play_and_every_day():
    assert _values("night_watch", _rows([_at(2026, 1, 15, 23, minute) for minute in range(3)])) == (0, 3)
    two_days = [_at(2026, 1, 15 + day, 12, minute) for day in range(2) for minute in range(10)]
    assert _values("speed_runner", _rows(two_days)) == (2, 2)
    episodes = _rows(two_days, item_type="Episode", series_name="Test Show")
    assert _values("binge_session", episodes) == (2, 2)


def test_episodes_are_not_movies():
    rows = _rows([_at(2026, 1, 15, 12, minute) for minute in range(5)], item_type="Episode")
    assert _values("speed_runner", rows) == (0, 0)


def test_binge_needs_one_named_series():
    moments = [_at(2026, 1, 15, 12, minute) for minute in range(10)]
    assert _values("binge_session", _rows(moments, item_type="Episode")) == (0, 0)
    assert _values("binge_session", _rows(moments, series_name="Test Show")) == (0, 0)
    split = [
        a_play(moment, item_id=f"item-{n}", item_type="Episode", series_name=f"Show {n % 2}")
        for n, moment in enumerate(moments)
    ]
    assert _values("binge_session", split) == (0, 0)


def test_butterfly_counts_the_genres_of_a_day():
    names = ["Action", "Comedy", "Drama", "Horror", "Romance"]
    moments = _split(_ACROSS_UTC_MIDNIGHT, 2, 3)
    rows = [a_play(moment, genres=name) for moment, name in zip(moments, names)]
    assert _values("secret_butterfly", rows) == (0, 1)
    moments = _split(_ACROSS_PARIS_MIDNIGHT, 2, 3)
    rows = [a_play(moment, genres=name) for moment, name in zip(moments, names)]
    assert _values("secret_butterfly", rows) == (1, 0)
    four = [a_play(_at(2026, 1, 15, 12), genres=", ".join(names[:4]))]
    assert _values("secret_butterfly", four) == (0, 0)
    assert _values("secret_butterfly", four + [a_play(_at(2026, 1, 15, 13), genres="Romance")]) == (1, 1)
    # Spelled differently, a genre is another one.
    cased = [a_play(_at(2026, 1, 15, 12), genres="Action, action, ACTION, Drama, Comedy")]
    assert _values("secret_butterfly", cased) == (1, 1)
    assert _values("secret_butterfly", [a_play(_at(2026, 1, 15, 12), genres=" , ,Action")]) == (0, 0)


def _watched(moment: datetime, seconds: int) -> Play:
    """That long without a pause."""
    return a_play(moment, counted_seconds=seconds, watched_by_hour=spread_over_hours(moment, seconds))


def test_sunday_adds_up_the_seconds_of_a_local_sunday():
    six_hours = 6 * 3600
    # Saturday 23:30 UTC is Sunday 00:30 in Paris, where Sunday 18:00 UTC is an hour closer to Monday.
    assert _values("secret_sunday", [_watched(_at(2026, 1, 17, 23, 30), six_hours)]) == (0, 1)
    assert _values("secret_sunday", [_watched(_at(2026, 1, 18, 18), six_hours)]) == (1, 0)
    assert _values("secret_sunday", [_watched(_at(2026, 7, 18, 22, 0), six_hours)]) == (0, 1)
    too_short = [_watched(_at(2026, 1, 18, 12), six_hours - 1)]
    assert _values("secret_sunday", too_short) == (0, 0)
    two_parts = [
        _watched(_at(2026, 1, 18, 12), six_hours - 1),
        _watched(_at(2026, 1, 18, 20), 1),
    ]
    assert _values("secret_sunday", two_parts) == (1, 1)
    two_sundays = [
        _watched(_at(2026, 1, 18, 12), six_hours - 1),
        _watched(_at(2026, 1, 25, 12), six_hours - 1),
    ]
    assert _values("secret_sunday", two_sundays) == (0, 0)


def test_marathon_counts_the_days_of_eight_hours():
    eight_hours = 8 * 3600
    # From midnight to eight in Paris, then from midnight to eight in UTC.
    in_paris, in_utc = _at(2026, 1, 15, 23), _at(2026, 1, 16)
    assert _values("marathon_hours", [_watched(in_paris, eight_hours)]) == (0, 1)
    assert _values("marathon_hours", [_watched(in_utc, eight_hours)]) == (1, 1)
    assert _values("marathon_hours", [_watched(in_utc + timedelta(hours=16), eight_hours)]) == (1, 0)
    halves = [_watched(in_paris, eight_hours // 2), _watched(_at(2026, 1, 16, 12), eight_hours // 2)]
    assert _values("marathon_hours", halves) == (0, 1)
    next_week = [_watched(in_paris + timedelta(days=7), eight_hours)]
    assert _values("marathon_hours", halves + next_week) == (0, 2)


def test_a_day_holds_the_hours_watched_in_it_not_those_of_the_day_before():
    """Ten hours begun at eight in the evening: four of them on that day, six on the next."""
    evening = _watched(_at(2026, 1, 17, 20), 10 * 3600)
    assert value_of("marathon_hours", [evening], UTC) == 0
    assert value_of("secret_sunday", [evening], UTC) == 1
    assert value_of("marathon_hours", [evening, _watched(_at(2026, 1, 17, 8), 4 * 3600)], UTC) == 1


def test_weekend_counts_saturday_and_sunday_on_the_local_clock():
    # Friday 23:30 UTC is Saturday in Paris, Sunday 23:30 UTC is Monday.
    friday_night = a_play(_at(2026, 1, 16, 23, 30))
    sunday_night = a_play(_at(2026, 1, 18, 23, 30))
    saturday = a_play(_at(2026, 1, 17, 12))
    sunday = a_play(_at(2026, 1, 18, 12))
    assert _values("weekend_plays", [friday_night]) == (0, 1)
    assert _values("weekend_plays", [sunday_night]) == (1, 0)
    assert _values("weekend_plays", [saturday, sunday]) == (2, 2)
    assert _values("weekend_plays", [friday_night, saturday, sunday, sunday_night]) == (3, 3)
    next_weekend = a_play(_at(2026, 1, 24, 12))
    assert _values("weekend_plays", [saturday, next_weekend]) == (1, 1)
    assert _values("weekend_plays", []) == (0, 0)


def test_gourmet_needs_seven_noons_in_a_row():
    # 11:30 UTC is 12:30 in Paris in January.
    noons = [_at(2026, 1, 10 + day, 11, 30) for day in range(7)]
    assert _values("secret_gourmet", _rows(noons)) == (0, 7)
    assert _values("secret_gourmet", _rows(noons[:6])) == (0, 0)
    assert _values("secret_gourmet", _rows(noons[:3] + noons[4:])) == (0, 0)
    # 10:30 UTC is 12:30 in July, 11:00 UTC is 13:00.
    july = [_at(2026, 7, 10 + day, 10, 30) for day in range(7)]
    assert _values("secret_gourmet", _rows(july)) == (0, 7)
    assert _values("secret_gourmet", _rows([_at(2026, 7, 10 + day, 11) for day in range(7)])) == (0, 0)
    assert _values("secret_gourmet", _rows([_at(2026, 1, 10 + day, 12) for day in range(7)])) == (7, 0)


def test_the_days_the_clocks_change_are_one_day_on_the_calendar():
    saga = {f"item-{n}": Title(2001, "fr", None, 7, removed=False, name="Test Movie") for n in range(3)}

    def trilogy(moments: list[datetime]) -> tuple[int, int]:
        return tuple(value_of("secret_triple", _rows(moments), zone, titles=saga) for zone in (UTC, PARIS))

    # March 29 has 23 hours in Paris, October 25 has 25.
    short_day = [_at(2026, 3, 28, 23), _at(2026, 3, 29, 12), _at(2026, 3, 29, 21, 59)]
    assert trilogy(short_day) == (0, 1)
    next_day = [_at(2026, 3, 28, 23), _at(2026, 3, 29, 12), _at(2026, 3, 29, 22)]
    assert trilogy(next_day) == (0, 0)
    long_day = [_at(2026, 10, 24, 22), _at(2026, 10, 25, 12), _at(2026, 10, 25, 22, 59)]
    assert trilogy(long_day) == (0, 1)
    next_day = [_at(2026, 10, 24, 22), _at(2026, 10, 25, 12), _at(2026, 10, 25, 23)]
    assert trilogy(next_day) == (0, 0)
    # 04:30 comes an hour later in October, and an hour sooner in March.
    assert _values("night_watch", [a_play(_at(2026, 10, 25, 3, 30))]) == (1, 1)
    assert _values("night_watch", [a_play(_at(2026, 10, 25, 4, 0))]) == (1, 0)
    assert _values("night_watch", [a_play(_at(2026, 3, 29, 2, 59))]) == (1, 1)
    assert _values("night_watch", [a_play(_at(2026, 3, 29, 3, 0))]) == (1, 0)
