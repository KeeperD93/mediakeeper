"""The exploits of endurance count what was really watched: neither a pause, nor a window left open."""
from datetime import UTC, datetime, timedelta

import pytest

from models.playback_stats import PlaybackPauseEvent, PlaybackSession
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.trophy_rules import RULES, Play, load_player
from services.portal.trophy_rules._player import Break
from services.settings import set_setting
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_rule_helpers import a_play, player_of, value_of

TEN = datetime(2026, 3, 10, 22, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
EXPLOITS = ("secret_no_life", "secret_allnight", "secret_ultramarathon", "secret_bgNoise")


def _watch(start: datetime, hours: float, item: str = "item-1", *, idle: int = 0, **fields) -> Play:
    """``hours`` on the clock, ``idle`` minutes of them in short pauses the collector saw (``_short``)."""
    length = HOUR * hours
    return a_play(start, **{
        "item_id": item, "ended_at": start + length, "counted_seconds": int(length.total_seconds()) - 60 * idle, **fields,
    })


def _films(start: datetime, count: int, *, gap: timedelta = MINUTE, hours: float = 2, **fields) -> list[Play]:
    """As many films in a row, ``gap`` between them."""
    return [_watch(start + n * (HOUR * hours + gap), hours, f"item-{n}", **fields) for n in range(count)]


def _short(start: datetime, minutes: int, item: str = "item-1") -> list[Break]:
    """Pauses of four minutes, one every quarter of an hour, ``minutes`` in all."""
    return [_pause(item, start + 15 * MINUTE * (n + 1), 4) for n in range(minutes // 4)]


def _pause(item: str, start: datetime, minutes: int) -> Break:
    return Break(item, start, start + MINUTE * minutes, 60 * minutes)


def test_hours_in_a_row_are_those_of_several_titles():
    """One play lasts no longer than its title: a day of films used to be out of reach."""
    day = _films(TEN, 12)
    assert [value_of(key, day) for key in ("secret_ultramarathon", "secret_bgNoise")] == [1, 1]
    assert [value_of(key, day[:-1]) for key in ("secret_ultramarathon", "secret_bgNoise")] == [0, 1]
    assert value_of("secret_bgNoise", day[:3]) == 0
    noise = RULES["secret_bgNoise"].read(player_of(day))
    assert noise.reached(1) == day[3].ended_at


def test_hours_in_a_row_are_dated_once_what_links_them_has_closed():
    """Two films half an hour apart, and a tablet playing over the gap that closes after both: at the
    end of the second film, nothing made one run of them yet."""
    films = [_watch(TEN, 4), _watch(TEN + 4.5 * HOUR, 4, "item-2")]
    tablet = _watch(TEN + 3.9 * HOUR, 5.1, "item-3")._replace(watched_seconds=round(5.1 * 3600), counted_seconds=3600)
    noise = RULES["secret_bgNoise"]
    assert noise.read(player_of([*films, tablet])).steps == (tablet.ended_at,)
    assert noise.read(player_of([*films, tablet._replace(ended_at=films[1].started_at)])).steps == (films[1].ended_at,)


@pytest.mark.parametrize(("minutes", "held"), [(5, 1), (6, 0)])
def test_a_break_of_five_minutes_at_most_keeps_the_run_going(minutes, held):
    assert value_of("secret_bgNoise", _films(TEN, 4, gap=MINUTE * minutes)) == held
    # A pause within a film is a break like the one between two films.
    paused = [_pause("item-1", TEN + 3 * HOUR, minutes)]
    assert value_of("secret_bgNoise", _films(TEN, 5, gap=MINUTE), breaks=paused) == held
    # That of a title nobody was watching then is of no play here.
    elsewhere = [_pause("item-1", TEN - 3 * HOUR, minutes), _pause("another", TEN + 3 * HOUR, minutes)]
    assert value_of("secret_bgNoise", _films(TEN, 4), breaks=elsewhere) == 1


def test_a_night_allows_forty_minutes_of_breaks_in_all():
    night = [_watch(TEN, 2, idle=20), _watch(TEN + 2 * HOUR, 3, "item-2", idle=20), _watch(TEN + 5 * HOUR, 3, "item-3")]
    breaks = _short(TEN, 20) + _short(TEN + 2 * HOUR, 20, "item-2")
    assert value_of("secret_allnight", night, breaks=breaks) == 1
    one_more = [*night[:2], night[2]._replace(counted_seconds=3 * 3600 - 60)]
    assert value_of("secret_allnight", one_more, breaks=[*breaks, _pause("item-3", TEN + 6 * HOUR, 1)]) == 0
    # Those before the night take nothing from it.
    before = _watch(TEN - 3 * HOUR, 3, "item-0", idle=40)
    assert value_of("secret_allnight", [before, *night], breaks=breaks + _short(TEN - 3 * HOUR, 40, "item-0")) == 1


@pytest.mark.parametrize(("minutes", "held"), [(5, 1), (6, 0)])
def test_a_player_silent_for_longer_than_a_break_cuts_the_run(minutes, held):
    """The television went off without a pause: only the time that did not count tells, not when."""
    films = _films(TEN, 5)
    films[2] = _watch(films[2].started_at, 2, "item-2", idle=minutes)
    assert value_of("secret_bgNoise", films) == held
    # Two devices at once: the time one of them takes from the other was watched all the same.
    on_two = [films[2]._replace(watched_seconds=7200), a_play(films[2].started_at, item_id="phone", counted_seconds=60 * minutes, ended_at=films[2].ended_at, watched_seconds=7200)]
    assert value_of("secret_bgNoise", [*films[:2], *on_two, *films[3:]]) == 1


def test_a_window_left_open_all_night_is_no_night():
    """The cinema of the empty room: two minutes watched, the page still there a day later."""
    left_open = _watch(TEN - 10 * MINUTE, 25)._replace(counted_seconds=120)
    assert [value_of(key, [left_open]) for key in EXPLOITS] == [0] * 4


def test_two_days_only_count_the_hours_inside_them():
    long_ones = [_watch(TEN, 20), _watch(TEN + 47 * HOUR, 10, "item-2")]
    assert value_of("secret_no_life", long_ones) == 0
    assert value_of("secret_no_life", [long_ones[0], _watch(TEN + 44 * HOUR, 10, "item-2")]) == 1
    # From the second play on, two days hold them all.
    assert value_of("secret_no_life", [_watch(TEN - 30 * HOUR, 1, "item-0"), _watch(TEN, 14), _watch(TEN + 38 * HOUR, 10, "item-2")]) == 1


@pytest.mark.parametrize("key", EXPLOITS)
@pytest.mark.parametrize("fields", [{"measured": False}, {"ended_at": None}, {"counted_seconds": 0}])
def test_an_exploit_needs_time_the_collector_measured(key, fields):
    day = _films(TEN, 13)
    assert value_of(key, day) == 1
    assert value_of(key, [play._replace(**fields) for play in day]) == 0


async def _check(db, *plays: dict) -> set[str]:
    alice, _ = await make_portal_user(db, username="alice")
    await seed_achievements(db)
    await set_setting(db, "stats.exclusions", '[{"mode": "exact", "value": "Test Intro"}]')
    for n, play in enumerate(plays):
        seconds = play.pop("seconds")
        db.add(PlaybackSession(**{
            "session_key": f"play-{n}", "user_id": "emby-alice", "user_name": "alice", "item_id": f"item-{n}",
            "item_name": "Test Movie", "item_type": "Movie", "last_seen_at": play["ended_at"], "is_active": False,
            "measured": True, "watched_seconds": seconds, "exclusive_seconds": seconds, **play,
        }))
    await db.commit()
    return {unlock["achievement_id"] for unlock in await check_all_achievements(db, alice.id)}


@pytest.mark.asyncio
async def test_a_title_left_out_of_the_statistics_makes_no_night(db_session):
    whole_day = {"started_at": TEN, "ended_at": TEN + 25 * HOUR, "seconds": 25 * 3600}
    assert (await _check(db_session, {**whole_day, "item_name": "Test Intro"})).isdisjoint(EXPLOITS)


@pytest.mark.asyncio
async def test_a_day_of_films_in_a_row_gives_the_four_of_them(db_session):
    films = [
        {"started_at": TEN + n * 2 * HOUR, "ended_at": TEN + (n + 1) * 2 * HOUR, "seconds": 7200} for n in range(13)
    ]
    assert set(EXPLOITS) <= await _check(db_session, *films)


@pytest.mark.asyncio
async def test_the_pauses_of_a_player_are_read_with_their_place(db_session):
    alice, _ = await make_portal_user(db_session, username="alice")
    db_session.add(PlaybackPauseEvent(
        session_key="play-1", user_id="emby-alice", user_name="alice", item_id="item-1", item_name="Test Movie",
        item_type="Movie", pause_started_at=TEN, resumed_at=TEN + 6 * MINUTE, duration_seconds=360,
    ))
    await db_session.commit()
    player = await load_player(db_session, alice.id, ["secret_bgNoise"])
    assert player.breaks == [_pause("item-1", TEN, 6)]
