"""Trophy rules on the local clock: each rule on both sides of its limit, in UTC and in Paris."""
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from services.portal.play_streak import longest_streak
from services.portal.trophy_rules import RULES, Inventory, Others, Play
from services.portal.trophy_rules._calendar import easter_sunday
from services.portal.trophy_rules._others import OtherPlay
from tests._trophy_rule_helpers import a_play, player_of, value_of

PARIS = ZoneInfo("Europe/Paris")


def _at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


def _rows(moments: list[datetime], **fields) -> list[Play]:
    """One play per moment, each on a title of its own."""
    return [a_play(moment, item_id=f"item-{n}", **fields) for n, moment in enumerate(moments)]


def _values(condition: str, rows: list[Play]) -> tuple[int, int]:
    """The value of a rule in UTC, then in Paris."""
    return value_of(condition, rows, UTC), value_of(condition, rows, PARIS)


@pytest.mark.parametrize(
    ("condition", "moment", "in_utc", "in_paris"),
    [
        # Paris is UTC+1 in January and UTC+2 in July.
        ("night_watch", _at(2026, 1, 15, 22, 59), 0, 0),  # 23:59
        ("night_watch", _at(2026, 1, 15, 23, 0), 0, 1),  # 00:00
        ("night_watch", _at(2026, 1, 16, 3, 59), 1, 1),  # 04:59
        ("night_watch", _at(2026, 1, 16, 4, 0), 1, 0),  # 05:00
        ("night_watch", _at(2026, 7, 15, 21, 59), 0, 0),  # 23:59
        ("night_watch", _at(2026, 7, 15, 22, 0), 0, 1),  # 00:00
        ("night_watch", _at(2026, 7, 16, 3, 0), 1, 0),  # 05:00
        ("secret_early_bird", _at(2026, 1, 16, 3, 59), 0, 0),  # 04:59
        ("secret_early_bird", _at(2026, 1, 16, 4, 0), 0, 1),  # 05:00
        ("secret_early_bird", _at(2026, 1, 16, 5, 0), 1, 0),  # 06:00
        ("secret_early_bird", _at(2026, 7, 16, 3, 0), 0, 1),  # 05:00
        ("secret_countdown", _at(2026, 1, 15, 22, 58, 59), 0, 0),  # 23:58:59
        ("secret_countdown", _at(2026, 1, 15, 22, 59), 0, 1),  # 23:59:00
        ("secret_countdown", _at(2026, 1, 15, 23, 1, 59), 0, 1),  # 00:01:59
        ("secret_countdown", _at(2026, 1, 15, 23, 2), 0, 0),  # 00:02:00
        ("secret_countdown", _at(2026, 1, 15, 23, 59), 1, 0),  # 00:59
        ("secret_countdown", _at(2026, 7, 15, 21, 59), 0, 1),  # 23:59
    ],
)
def test_rules_on_the_hour_of_a_play(condition, moment, in_utc, in_paris):
    assert _values(condition, [a_play(moment)]) == (in_utc, in_paris)


@pytest.mark.parametrize(
    ("started", "minutes", "in_utc", "in_paris"),
    [
        (_at(2025, 12, 31, 22, 0), 59, 0, 0),  # over at 23:59 in Paris
        (_at(2025, 12, 31, 22, 0), 60, 0, 1),  # at midnight in Paris
        (_at(2025, 12, 31, 22, 0), 120, 1, 1),  # at both midnights
        (_at(2025, 12, 31, 23, 0), 30, 0, 1),  # started on the stroke of midnight in Paris
        (_at(2025, 12, 31, 23, 1), 30, 0, 0),  # a minute late
        (_at(2026, 12, 30, 23, 30), 60, 0, 0),  # another night
    ],
)
def test_the_new_year_comes_while_a_title_is_playing(started, minutes, in_utc, in_paris):
    ended = started + timedelta(minutes=minutes)
    assert _values("secret_newyear", [a_play(started, ended_at=ended, completed_at=ended)]) == (in_utc, in_paris)
    # Counted as watched before midnight, during the last scene: it was still playing.
    assert _values("secret_newyear", [a_play(started, ended_at=ended)]) == (in_utc, in_paris)
    assert _values("secret_newyear", [a_play(started, ended_at=ended, completed_at=None)]) == (0, 0)


@pytest.mark.parametrize(("completed", "ended", "earned"), [(-10, 15, 15), (0, 15, 0), (5, 15, 5)])
def test_the_new_year_is_never_earned_on_the_day_before(completed, ended, earned):
    """In minutes from midnight in Paris: watched to the end before it, during the last scene, or after."""
    midnight, minute = _at(2025, 12, 31, 23, 0), timedelta(minutes=1)
    play = a_play(midnight - 90 * minute, completed_at=midnight + completed * minute, ended_at=midnight + ended * minute)
    assert RULES["secret_newyear"].read(player_of([play], PARIS)).steps == (midnight + earned * minute,)


def test_the_new_year_is_dated_by_the_first_title_that_gives_it():
    """One left on its last scene until the next day, another finished a little after midnight."""
    midnight, minute = _at(2025, 12, 31, 23, 0), timedelta(minutes=1)
    left = a_play(midnight - 90 * minute, completed_at=midnight - 10 * minute, ended_at=midnight + timedelta(days=1))
    other = a_play(midnight - 60 * minute, item_id="item-2", completed_at=midnight + 5 * minute, ended_at=midnight + 9 * minute)
    assert RULES["secret_newyear"].read(player_of([left, other], PARIS)).steps == (midnight + 5 * minute,)


@pytest.mark.parametrize(
    ("moment", "genres", "in_utc", "in_paris"),
    [
        (_at(2026, 2, 12, 23, 30), "Horror", 0, 1),  # Friday the 13th at 00:30
        (_at(2026, 2, 13, 22, 59), "Horreur, Comedy", 1, 1),  # 23:59 the same day
        (_at(2026, 2, 13, 23, 0), " horror ", 1, 0),  # Saturday at 00:00
        (_at(2025, 6, 12, 22, 0), "Horror", 0, 1),  # summer: Friday the 13th at 00:00
        (_at(2026, 2, 13, 12, 0), "Comedy", 0, 0),
        (_at(2026, 2, 13, 12, 0), None, 0, 0),
        (_at(2026, 1, 13, 12, 0), "Horror", 0, 0),  # a Tuesday the 13th
        (_at(2026, 2, 20, 12, 0), "Horror", 0, 0),  # a Friday the 20th
    ],
)
def test_friday_the_13th(moment, genres, in_utc, in_paris):
    assert _values("secret_friday13", [a_play(moment, genres=genres)]) == (in_utc, in_paris)


@pytest.mark.parametrize(
    ("moment", "genres", "in_utc", "in_paris"),
    [
        (_at(2026, 6, 20, 21, 59), "Action", 0, 0),  # 23:59 on June 20
        (_at(2026, 6, 20, 22, 0), "Action", 0, 1),  # 00:00 on June 21
        (_at(2026, 9, 22, 21, 59), "Aventure", 1, 1),  # 23:59 on September 22
        (_at(2026, 9, 22, 22, 0), "adventure", 1, 0),  # 00:00 on September 23
        (_at(2026, 7, 15, 12, 0), "Comedy", 0, 0),
        (_at(2026, 7, 15, 12, 0), None, 0, 0),
    ],
)
def test_summer(moment, genres, in_utc, in_paris):
    assert _values("secret_summer", [a_play(moment, genres=genres)]) == (in_utc, in_paris)


@pytest.mark.parametrize(
    ("moment", "genres", "in_utc", "in_paris"),
    [
        (_at(2026, 10, 30, 23, 59), "Horror", 0, 1),  # 00:59 on October 31
        (_at(2026, 10, 31, 22, 59), "Horreur, Comedy", 1, 1),  # 23:59 the same day
        (_at(2026, 10, 31, 23, 0), " horror ", 1, 0),  # 00:00 on November 1
        (_at(2026, 10, 31, 12, 0), "Comedy", 0, 0),
        (_at(2026, 10, 31, 12, 0), None, 0, 0),
        (_at(2026, 10, 30, 12, 0), "Horror", 0, 0),  # the day before
    ],
)
def test_halloween(moment, genres, in_utc, in_paris):
    assert _values("secret_halloween", [a_play(moment, genres=genres)]) == (in_utc, in_paris)


@pytest.mark.parametrize(
    ("moment", "genres", "in_utc", "in_paris"),
    [
        (_at(2026, 2, 13, 23, 59), "Romance", 0, 1),  # 00:59 on February 14
        (_at(2026, 2, 14, 22, 59), "Comedy, Romance", 1, 1),  # 23:59 the same day
        (_at(2026, 2, 14, 23, 0), " romance ", 1, 0),  # 00:00 on February 15
        (_at(2026, 2, 14, 12, 0), "Drama", 0, 0),
        (_at(2026, 2, 14, 12, 0), None, 0, 0),
        (_at(2026, 2, 15, 12, 0), "Romance", 0, 0),  # the day after
    ],
)
def test_valentine(moment, genres, in_utc, in_paris):
    assert _values("secret_valentine", [a_play(moment, genres=genres)]) == (in_utc, in_paris)


@pytest.mark.parametrize(
    ("moment", "genres", "in_utc", "in_paris"),
    [
        # Easter Sunday falls on April 5 in 2026 and on March 28 in 2027.
        (_at(2026, 4, 4, 22, 59), "Family", 0, 1),  # 00:59 on April 5
        (_at(2026, 4, 5, 21, 59), "Familial, Comedy", 1, 1),  # 23:59 the same day
        (_at(2026, 4, 5, 22, 0), " famille ", 1, 0),  # 00:00 on April 6
        (_at(2027, 3, 28, 12, 0), "Family", 1, 1),  # the next year, another date
        (_at(2026, 4, 5, 12, 0), "Horror", 0, 0),
        (_at(2026, 4, 5, 12, 0), None, 0, 0),
        (_at(2026, 3, 28, 12, 0), "Family", 0, 0),  # Easter of the year after
        (_at(2026, 4, 12, 12, 0), "Family", 0, 0),  # the Sunday after Easter
    ],
)
def test_easter(moment, genres, in_utc, in_paris):
    assert _values("secret_easter", [a_play(moment, genres=genres)]) == (in_utc, in_paris)


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (1981, date(1981, 4, 19)),
        (2020, date(2020, 4, 12)),
        (2021, date(2021, 4, 4)),
        (2022, date(2022, 4, 17)),
        (2023, date(2023, 4, 9)),
        (2024, date(2024, 3, 31)),
        (2025, date(2025, 4, 20)),
        (2026, date(2026, 4, 5)),
        (2027, date(2027, 3, 28)),
        (2028, date(2028, 4, 16)),
        (2030, date(2030, 4, 21)),
        (2038, date(2038, 4, 25)),  # the latest Easter can fall
    ],
)
def test_easter_sunday_matches_the_calendar(year, expected):
    assert easter_sunday(year) == expected
    assert easter_sunday(year).weekday() == 6


@pytest.mark.parametrize(
    ("moment", "item_name", "in_utc", "in_paris"),
    [
        (_at(2026, 12, 24, 23, 0), "A Test Christmas", 0, 1),  # 00:00 on December 25
        (_at(2026, 12, 25, 22, 59), "Un Noël de test", 1, 1),  # 23:59 on December 25
        (_at(2026, 12, 25, 23, 0), "Test Xmas", 1, 0),  # 00:00 on December 26
        (_at(2026, 12, 25, 12, 0), "Santa Test", 1, 1),
        (_at(2026, 12, 25, 12, 0), "Réveillon de test", 1, 1),
        (_at(2026, 12, 25, 12, 0), "NOEL EN MAJUSCULES", 1, 1),
        (_at(2026, 12, 25, 12, 0), "Test Movie", 0, 0),
        (_at(2026, 12, 25, 12, 0), "Santaverde Test", 0, 0),  # a word that merely starts alike
        (_at(2026, 12, 24, 20, 0), "A Test Christmas", 0, 0),  # the evening before
        (_at(2026, 7, 25, 12, 0), "A Test Christmas", 0, 0),  # right title and day, wrong month
    ],
)
def test_christmas_reads_the_title(moment, item_name, in_utc, in_paris):
    """No genre names a Christmas movie: the title does, in either language."""
    assert _values("secret_christmas", [a_play(moment, item_name=item_name)]) == (in_utc, in_paris)


def test_christmas_counts_movies_only():
    moment = _at(2026, 12, 25, 12, 0)
    assert _values("secret_christmas", [a_play(moment, item_name="A Test Christmas")]) == (1, 1)
    for item_type in ("Episode", "Video"):
        row = a_play(moment, item_name="A Test Christmas", item_type=item_type)
        assert _values("secret_christmas", [row]) == (0, 0)


@pytest.mark.parametrize(
    ("condition", "moment", "genres"),
    [
        ("secret_friday13", _at(2026, 2, 13, 12, 0), "Horror"),
        ("secret_summer", _at(2026, 7, 15, 12, 0), "Adventure"),
        ("secret_halloween", _at(2026, 10, 31, 12, 0), "Horror"),
        ("secret_valentine", _at(2026, 2, 14, 12, 0), "Romance"),
        ("secret_easter", _at(2026, 4, 5, 12, 0), "Family"),
    ],
)
@pytest.mark.parametrize("item_type", ["Episode", "Video"])
def test_genre_trophies_count_movies_only(condition, moment, genres, item_type):
    """Their descriptions name a movie: an episode or a home video of the genre counts for nothing."""
    assert _values(condition, [a_play(moment, genres=genres)]) == (1, 1)
    assert _values(condition, [a_play(moment, genres=genres, item_type=item_type)]) == (0, 0)


def test_half_hour_zones_keep_their_minutes():
    kolkata = ZoneInfo("Asia/Kolkata")
    assert value_of("secret_countdown", [a_play(_at(2026, 1, 15, 18, 29))], kolkata) == 1  # 23:59
    assert value_of("secret_countdown", [a_play(_at(2026, 1, 15, 18, 28))], kolkata) == 0  # 23:58


@pytest.mark.parametrize(
    ("condition", "moment", "in_utc", "in_paris"),
    [
        ("secret_ghost", _at(2026, 1, 15, 22, 59), 0, 0),  # 23:59
        ("secret_ghost", _at(2026, 1, 15, 23, 0), 0, 1),  # 00:00
        ("secret_ghost", _at(2026, 1, 16, 3, 59), 1, 1),  # 04:59
        ("secret_ghost", _at(2026, 1, 16, 4, 0), 1, 0),  # 05:00
        ("secret_ghost", _at(2026, 10, 25, 0, 30), 1, 1),  # 02:30, for the first time that night
        ("secret_lonely", _at(2026, 12, 24, 18, 59), 0, 0),  # 19:59 on the 24th
        ("secret_lonely", _at(2026, 12, 24, 19, 0), 0, 1),  # 20:00
        ("secret_lonely", _at(2026, 12, 24, 23, 59), 1, 1),  # 00:59 on the 25th
        ("secret_lonely", _at(2026, 12, 25, 1, 0), 1, 0),  # 02:00
        ("secret_lonely", _at(2026, 12, 31, 20, 0), 1, 1),  # 21:00 on the 31st
        ("secret_lonely", _at(2027, 1, 1, 0, 59), 1, 1),  # 01:59 on the 1st
        ("secret_lonely", _at(2026, 12, 31, 12, 0), 0, 0),  # not an evening
        ("secret_lonely", _at(2026, 12, 30, 21, 0), 0, 0),  # another one
        ("secret_lonely", _at(2027, 1, 1, 21, 0), 0, 0),
    ],
)
def test_the_hours_to_be_alone_at_follow_the_local_clock(condition, moment, in_utc, in_paris):
    somebody_else = Others([OtherPlay("item-9", _at(2025, 6, 1, 12), _at(2025, 6, 1, 13))])
    film = [a_play(moment, ended_at=moment + timedelta(hours=1))]
    values = tuple(value_of(condition, film, zone, others=somebody_else) for zone in (UTC, PARIS))
    assert values == (in_utc, in_paris)


def test_plays_without_a_start_are_left_out():
    assert player_of([a_play(None)], PARIS).dated == []
    assert _values("night_watch", [a_play(None)]) == (0, 0)


@pytest.mark.parametrize(
    ("zone", "moment"),
    [
        ("America/New_York", datetime(1, 1, 1, tzinfo=UTC)),
        ("Asia/Tokyo", datetime(9999, 12, 31, 23, tzinfo=UTC)),
    ],
)
def test_a_date_at_the_edge_of_the_calendar_breaks_no_rule(zone, moment):
    player = player_of([a_play(moment, ended_at=moment)], ZoneInfo(zone))
    assert player.plays[0].local_start == moment
    for key, rule in RULES.items():
        progress = rule.read(replace(player, counters=dict.fromkeys(RULES, ()), inventory=Inventory(has_aged=True)))
        assert progress is None or progress.value >= 0, key


def test_a_night_session_no_longer_breaks_a_streak():
    """22:22 UTC is 00:22 the next day in Paris: without it, a day looks empty."""
    rows = [a_play(_at(2026, 10, 14, 22, 22)), a_play(_at(2026, 10, 16, 16, 49))]
    assert longest_streak(player_of(rows, UTC).days) == 1
    assert longest_streak(player_of(rows, PARIS).days) == 2
