"""What counts as watched for a trophy: a title seen to the end, when it was, and which title it was."""
from datetime import UTC, datetime, timedelta

import pytest

from models.playback_stats import PlaybackSession
from services.portal.trophy_rules import RULES, Play, load_player
from services.portal.trophy_rules._player import Title
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_history_helpers import TICKS
from tests._trophy_rule_helpers import a_play, dropped, player_of, value_of

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
NIGHT = datetime(2026, 3, 10, tzinfo=UTC)
NEW_YEAR = datetime(2026, 1, 1, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


def _titles(count: int, gap: timedelta = HOUR / 2, **fields) -> list[Play]:
    return [a_play(NOON - 6 * HOUR + gap * n, **{"item_id": f"item-{n}", **fields}) for n in range(count)]


def _episodes(count: int, gap: timedelta = HOUR / 2, **fields) -> list[Play]:
    return _titles(count, gap, item_type="Episode", series_name="Test Show", **fields)


@pytest.mark.parametrize(("key", "plays"), [
    ("watch_movies", _titles(1)),
    ("watch_series", _episodes(1)),
    ("rewatch_count", _titles(5, item_id="item-1")),
    ("secret_nostalgia", _titles(2, DAY * 180, item_id="item-1")),
    ("speed_runner", _titles(5)),
    ("binge_session", _episodes(10)),
    ("night_watch", [a_play(NIGHT)]),
    ("secret_early_bird", [a_play(NIGHT + timedelta(hours=5))]),
    ("weekend_plays", [a_play(NOON - 3 * DAY)]),
    ("secret_newyear", [a_play(NEW_YEAR, ended_at=NEW_YEAR + HOUR)]),
    ("secret_friday13", [a_play(datetime(2026, 3, 13, 21, tzinfo=UTC), genres="Horror")]),
    ("secret_halloween", [a_play(datetime(2025, 10, 31, 21, tzinfo=UTC), genres="Horror")]),
    ("secret_valentine", [a_play(datetime(2026, 2, 14, 21, tzinfo=UTC), genres="Romance")]),
    ("secret_easter", [a_play(datetime(2026, 4, 5, 14, tzinfo=UTC), genres="Family")]),
    ("secret_christmas", [a_play(datetime(2025, 12, 25, 21, tzinfo=UTC), item_name="A Test Christmas")]),
    ("secret_summer", [a_play(datetime(2025, 9, 22, 21, tzinfo=UTC), genres="Adventure")]),
])
def test_a_title_started_counts_once_it_is_watched_to_the_end(key, plays):
    """Two minutes of each used to be enough."""
    assert value_of(key, plays) == 1
    assert value_of(key, [*plays[:-1], plays[-1]._replace(completed_at=None)]) == 0
    late = plays[-1].started_at + timedelta(hours=3)
    assert RULES[key].read(player_of([*plays[:-1], plays[-1]._replace(completed_at=late)])).steps[0] == late


def test_the_gourmet_finishes_what_he_starts_at_noon():
    week = [a_play(NOON + DAY * n, item_id=f"item-{n}", completed_at=NOON + DAY * n + HOUR) for n in range(7)]
    gourmet = RULES["secret_gourmet"].read(player_of(week))
    assert (gourmet.value, gourmet.reached(7)) == (7, NOON + DAY * 6 + HOUR)
    assert value_of("secret_gourmet", [*week[:3], week[3]._replace(completed_at=None), *week[4:]]) == 0


def test_faithful_counts_the_days_a_title_ends_on():
    """In a row or not, and the day it ends: a film of the evening finished past midnight is of the next one."""
    late = datetime(2026, 3, 10, 23, tzinfo=UTC)
    films = [
        a_play(NOON), a_play(NOON + HOUR, item_id="item-2"), dropped(NOON + 5 * DAY, item_id="item-3"),
        a_play(late, item_id="item-4", completed_at=late + 2 * HOUR), a_play(NOON + 40 * DAY, item_id="item-5"),
    ]
    faithful = RULES["secret_dedication"].read(player_of(films))
    assert [faithful.reached(day) for day in (1, 2, 3)] == [NOON, late + 2 * HOUR, NOON + 40 * DAY]
    assert faithful.value == 3


@pytest.mark.parametrize("key", ["speed_runner", "binge_session"])
def test_a_title_belongs_to_the_day_the_play_that_finished_it_started(key):
    """The last one of the evening ends after midnight: it is still one of that day."""
    plays = _titles(5) if key == "speed_runner" else _episodes(10)
    evening = datetime(2026, 3, 10, 23, 30, tzinfo=UTC)
    assert value_of(key, [*plays[:-1], plays[-1]._replace(started_at=evening, completed_at=evening + HOUR)]) == 1
    after_midnight = plays[-1]._replace(started_at=evening + HOUR, completed_at=evening + 2 * HOUR)
    assert value_of(key, [*plays[:-1], after_midnight]) == 0


def test_songs_are_neither_zapped_nor_given_up():
    """An album goes by in ten titles, and nothing ever says a song was listened to in full."""
    songs = [dropped(NOON + 2 * MINUTE * n, item_id=f"song-{n}", item_type="Audio") for n in range(10)]
    assert [value_of(key, songs) for key in ("secret_zapper", "secret_indecisive")] == [0, 0]
    films = [song._replace(item_type="Movie") for song in songs]
    assert [value_of(key, films) for key in ("secret_zapper", "secret_indecisive")] == [1, 1]


def test_giving_up_ten_titles_comes_before_finishing_one():
    left = [dropped(NOON + 5 * MINUTE * n, item_id=f"item-{n}") for n in range(10)]
    tenth = NOON + 46 * MINUTE

    def read(*others: Play):
        return RULES["secret_indecisive"].read(player_of([*left, *others]))

    assert read().reached(1) == tenth
    # A film of the evening takes nothing back, and one of the morning leaves no chance.
    assert read(a_play(NOON + 8 * HOUR, item_id="film")).reached(1) == tenth
    assert read(a_play(NOON - 3 * HOUR, item_id="film")).value == 0
    # Neither does the film running on the television meanwhile, as long as it is not over.
    assert read(a_play(NOON - HOUR, item_id="film", completed_at=NOON + HOUR)).reached(1) == tenth
    assert read(a_play(NOON - HOUR, item_id="film", completed_at=tenth - MINUTE)).value == 0
    # One of the day before is not of this day, and one still running is not given up.
    assert read(a_play(NOON - DAY, item_id="film")).reached(1) == tenth
    assert value_of("secret_indecisive", [*left[:-1], left[-1]._replace(ended_at=None)]) == 0


def test_an_imported_title_of_unknown_length_may_have_been_finished():
    """Ten episodes watched in a day with another tool: nothing says any was given up."""
    imported = [dropped(NOON + 30 * MINUTE * n, item_id=f"item-{n}", session_key=f"jsplugin_{n}") for n in range(10)]
    assert value_of("secret_indecisive", imported) == 0
    assert value_of("secret_indecisive", [play._replace(runtime_ticks=3600 * TICKS) for play in imported]) == 1


def test_episodes_imported_under_the_id_of_their_series_are_different_titles():
    plays = [
        play._replace(session_key=f"js_{n}", item_id="show-1", season_number=1, episode_number=n, item_name=f"Test Episode {n}")
        for n, play in enumerate(_episodes(10))
    ]
    assert value_of("binge_session", plays) == 1
    assert value_of("rewatch_count", plays) == 0
    again = [plays[0]._replace(started_at=NOON + DAY * n, completed_at=NOON + DAY * n) for n in range(5)]
    assert value_of("rewatch_count", again) == 1
    assert value_of("binge_session", again) == 0


def _here_and_imported(count: int, imported_as: str | None = None, **fields) -> list[Play]:
    """Episodes watched once each, then found again in the history of another tool, a few seconds off: with
    their numbers, or under a name alone."""
    here = [
        play._replace(season_number=1, episode_number=n, item_name=f"Test Title {n}") for n, play in
        enumerate(_episodes(count, MINUTE, genres="Drama", resolution="4K", audio_language="fre", **fields), start=1)
    ]
    return here + [
        play._replace(
            session_key=f"js_{n}", item_id="show-1", started_at=play.started_at + timedelta(seconds=5), runtime_ticks=3600 * TICKS,
            **({"season_number": None, "episode_number": None, "item_name": imported_as.format(n=n)} if imported_as else {}),
        ) for n, play in enumerate(here, start=1)
    ]


_NAMES = [None, "Test Title {n}", "TEST  TITLE {n}", "Test Show - s01e{n:02} - Test Title {n}"]


@pytest.mark.parametrize("imported_as", _NAMES)
@pytest.mark.parametrize(("key", "count", "fields"), [
    ("binge_session", 5, {}), ("secret_zapper", 3, {}), ("genre_master", 50, {}),
    ("secret_indecisive", 5, {"completed_at": None, "ended_at": NOON}),
])
def test_an_episode_watched_here_and_imported_as_well_is_one(key, count, fields, imported_as):
    assert value_of(key, _here_and_imported(count, imported_as, **fields)) == 0
    assert value_of(key, _here_and_imported(2 * count, imported_as, **fields)) == 1


@pytest.mark.parametrize("undated", [False, True])
def test_an_episode_nobody_numbered_is_one_too(undated):
    """Neither here nor in the import, which may not date it either."""
    plays = [
        play._replace(started_at=None, local_start=None) if play.imported and undated
        else play._replace(season_number=None, episode_number=None)
        for play in _here_and_imported(5, "Test Title {n}")
    ]
    assert value_of("secret_4k", plays) == 5


@pytest.mark.parametrize("key", ["binge_session", "secret_zapper"])
def test_a_season_is_not_doubled_by_the_titles_of_another(key):
    """« Episode 1 » of each: the import of tonight tells of the one played tonight."""
    tonight = _here_and_imported(5 if key == "binge_session" else 3, "Test Title {n}")
    for other in (-DAY, DAY):
        another = [
            play._replace(season_number=2, item_id=f"other-{n}", started_at=play.started_at + other, completed_at=play.completed_at + other)
            for n, play in enumerate(tonight) if not play.imported
        ]
        assert value_of(key, tonight + another) == 0


def test_the_lines_of_an_import_are_told_from_each_other():
    """Ten titles without a number are ten episodes, and one of them found again with its number is no more."""
    imported = [play for play in _here_and_imported(10, "Test Title {n}") if play.imported]
    assert value_of("binge_session", imported) == 1
    numbered = [play._replace(started_at=play.started_at + HOUR) for play in _here_and_imported(9) if play.imported]
    assert value_of("binge_session", imported[:9] + numbered) == 0


@pytest.mark.parametrize("imported_as", _NAMES)
@pytest.mark.parametrize("key", ["secret_4k", "secret_purist"])
def test_an_episode_under_two_ids_is_counted_once(key, imported_as):
    titles = {"show-1": Title(2000, "fr", None, None, removed=False, name="Test Show", is_series=True)}
    plays = _here_and_imported(3, imported_as, series_id="show-1")
    assert value_of(key, plays, titles=titles) == 3
    # Not numbered by one of the tools: under its own id, it is still the same.
    unnumbered = plays[0]._replace(season_number=None, episode_number=None)
    assert value_of(key, [*plays, unnumbered], titles=titles) == 3


def test_two_series_of_one_name_are_never_the_same_title_again():
    """The remake bears the name of the first one, and its episodes the same numbers."""
    first, remake = (
        [play._replace(item_id=f"{show}-1", season_number=1, episode_number=1) for play in _episodes(count, DAY)]
        for show, count in (("first", 1), ("remake", 4))
    )
    assert value_of("rewatch_count", first + remake) == 0
    half_a_year = [first[0], remake[0]._replace(started_at=NOON + 200 * DAY, completed_at=NOON + 200 * DAY)]
    assert value_of("secret_nostalgia", half_a_year) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(("key", "played", "runtime", "finished"), [
    ("js_1", 85, 100, True),
    ("jsplugin_1", 85, 100, True),
    ("js_1", 84, 100, False),
    ("js_1", 85, None, False),  # nobody knows how long it lasts
    ("play-1", 85, 100, False),  # the collector would have said so
])
async def test_an_imported_title_is_watched_once_its_played_time_reaches_the_end(db_session, key, played, runtime, finished):
    """An import only gives the time played, and the library pass the length of the title."""
    alice, _ = await make_portal_user(db_session, username="alice")
    ended = NOON + MINUTE * played
    db_session.add(PlaybackSession(
        session_key=key, user_id="emby-alice", user_name="alice", item_id="item-1", item_name="Test Movie", item_type="Movie",
        started_at=NOON, last_seen_at=ended, ended_at=ended, is_active=False, watched_seconds=played * 60, exclusive_seconds=played * 60,
        duration_ticks=0, position_ticks=played * 60 * TICKS, runtime_ticks=runtime and runtime * 60 * TICKS,
    ))
    await db_session.commit()
    player = await load_player(db_session, alice.id, ["watch_movies"], dated=True)
    assert [play.completed_at for play in player.finished] == ([ended] if finished else [])
    assert RULES["watch_movies"].read(player).steps == ([ended] if finished else [])
