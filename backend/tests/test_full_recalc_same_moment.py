"""Asked again about the moment of the simulation, the plan is the same: what goes on on the media server
meanwhile must not have the administrator begin again."""
from datetime import UTC, datetime

import pytest
from sqlalchemy import update

from models.playback_stats import (
    PlaybackCompletion,
    PlaybackPauseEvent,
    PlaybackSession,
)
from models.portal.profile import UserProfile
from services.portal.full_recalc import Given, plan_all
from services.portal.xp import level_floor_xp
from tests._full_recalc_helpers import (
    DAY,
    HOUR,
    MINUTE,
    NOW,
    earn,
    plan_of,
    said_of,
    two_players,
    user_of,
)
from tests._trophy_loss_helpers import NOON, watch

LONG = 72_000_000_000


@pytest.fixture
async def players(db_session) -> dict[str, int]:
    return await two_players(db_session)


def _play(name: str, started_at: datetime, until: datetime, *, seconds: int, over: bool, key: str = "play", **fields) -> PlaybackSession:
    return PlaybackSession(**{
        "session_key": f"{name}-{key}", "user_id": f"emby-{name}", "user_name": name, "item_id": "film", "item_name": "Test Movie", "item_type": "Movie",
        "started_at": started_at, "last_seen_at": until, "ended_at": until if over else None, "watched_seconds": seconds, "exclusive_seconds": seconds,
        "measured": True, "is_active": not over, "duration_ticks": LONG, **fields,
    })


async def test_one_more_pause(db_session, players):
    """The fifth of three minutes: a trophy, and one more play to look at once it is over."""
    film = {"user_id": "emby-alice", "user_name": "alice", "item_id": "film", "item_name": "Test Movie", "item_type": "Movie"}

    def pause(at: datetime) -> PlaybackPauseEvent:
        return PlaybackPauseEvent(session_key=f"p{at}", pause_started_at=at, resumed_at=at + 3 * MINUTE, duration_seconds=180, **film)

    db_session.add(_play("alice", NOW - DAY, NOW - DAY + HOUR, seconds=3600, over=True))
    db_session.add_all(pause(NOW - n * HOUR) for n in range(1, 5))
    await db_session.commit()
    known = await plan_all(db_session, NOW)

    db_session.add(pause(NOW - MINUTE))  # resumed two minutes later than the simulation
    await db_session.commit()

    assert (await plan_all(db_session, NOW)).fingerprint == known.fingerprint
    assert isinstance(said_of(await plan_of(db_session, players["alice"], as_of=NOW + HOUR), "secret_pipi"), Given)


@pytest.mark.parametrize(("seen", "then"), [
    (3600, {"last_seen_at": NOW + HOUR}),  # paused for an hour: five minutes together would be lost
    (600, {"last_seen_at": NOW + HOUR, "watched_seconds": 4200}),  # it plays on: they would be found
    (600, {"last_seen_at": NOW + HOUR, "ended_at": NOW + HOUR, "watched_seconds": 4200, "completed_at": NOW + HOUR}),
], ids=["pauses", "plays on", "is over"])
async def test_somebody_else_who_goes_on_playing(db_session, players, seen, then):
    """The film both watch. What Bob has seen of it is told once it is over: the check that follows a play of Alice will."""
    db_session.add_all([
        _play("alice", NOW - HOUR, NOW - HOUR / 2, seconds=1800, over=True), _play("bob", NOW - HOUR, NOW - MINUTE / 4, seconds=seen, over=False),
    ])
    await db_session.commit()
    known = await plan_all(db_session, NOW)

    await db_session.execute(update(PlaybackSession).where(PlaybackSession.user_name == "bob").values(**then))
    db_session.add(_play("bob", NOW + HOUR, NOW + 2 * HOUR, seconds=3600, over=True, key="later"))
    await db_session.commit()

    assert await plan_all(db_session, NOW) == known
    assert said_of(await plan_of(db_session, players["alice"]), "secret_sync") is None


async def test_nobody_was_alone_while_another_was_playing(db_session, players):
    """He still is: that he was there is certain."""
    night = NOW.replace(hour=3)
    db_session.add_all([
        _play("bob", night - 9 * DAY, night - 9 * DAY + HOUR, seconds=3600, over=True, key="before"),
        _play("alice", night - HOUR, night, seconds=3600, over=True, completed_at=night),
        _play("bob", night - 2 * HOUR, night - HOUR / 2, seconds=3600, over=False),
    ])
    await db_session.commit()
    known = await plan_all(db_session, NOW)
    assert said_of(await plan_of(db_session, players["alice"]), "secret_ghost") is None

    await db_session.execute(update(PlaybackSession).where(PlaybackSession.session_key == "bob-play").values(ended_at=NOW + HOUR, last_seen_at=NOW + HOUR))
    await db_session.commit()
    assert await plan_all(db_session, NOW) == known


async def test_somebody_who_comes_after_makes_nobody_alone(db_session, players):
    """These trophies ask for another who watches: until then, there was nobody."""
    night = NOW.replace(hour=3)
    db_session.add(_play("alice", night - HOUR, night, seconds=3600, over=True, completed_at=night))
    await db_session.commit()
    known = await plan_all(db_session, NOW)
    db_session.add(_play("bob", NOW + MINUTE, NOW + HOUR, seconds=3600, over=False))
    await db_session.commit()
    assert await plan_all(db_session, NOW) == known


async def test_a_play_nothing_will_close_counts_for_what_it_is(db_session, players):
    """The server stopped in the middle, two days ago. What began less than a day ago may go on."""
    db_session.add(_play("alice", NOW - 25 * HOUR, NOW - 24 * HOUR, seconds=3600, over=False, completed_at=NOW - 24 * HOUR))
    await db_session.commit()
    assert said_of(await plan_of(db_session, players["alice"]), "secret_first_play").at == NOW - 25 * HOUR
    assert said_of(await plan_of(db_session, players["alice"], as_of=NOW - 2 * HOUR), "secret_first_play") is None


async def test_a_film_finished_an_hour_ago_counts(db_session, players):
    """Only what still plays is left out, not the whole of the last day."""
    db_session.add(_play("alice", NOW - 2 * HOUR, NOW - HOUR, seconds=3600, over=True, completed_at=NOW - HOUR))
    await db_session.commit()
    assert said_of(await plan_of(db_session, players["alice"]), "secret_first_play").at == NOW - 2 * HOUR


@pytest.mark.parametrize("what", ["a film", "a visit"])
async def test_the_xp_earned_since_makes_no_level_of_that_moment(db_session, players, what):
    alice = await user_of(db_session, "alice")
    alice_id = alice.id
    await watch(db_session, alice, *range(3))
    await db_session.execute(update(PlaybackCompletion).values(exclusive_seconds=3600))
    await db_session.commit()
    short = level_floor_xp(5) - 10 - (await plan_of(db_session, alice_id)).total_xp
    await earn(db_session, alice_id, "daily_login", "2026-01-01", short, datetime(2026, 1, 1, tzinfo=UTC))
    await db_session.commit()
    known = await plan_all(db_session, NOW)
    assert said_of(await plan_of(db_session, alice_id), "veteran_1") is None

    if what == "a film":
        await watch(db_session, await user_of(db_session, "alice"), 98, item="late-{n}")  # one day after the simulation
        await db_session.execute(update(PlaybackCompletion).values(exclusive_seconds=3600))
        await db_session.execute(update(UserProfile).where(UserProfile.user_id == alice_id).values(xp=UserProfile.xp + 40))
    else:
        await earn(db_session, alice_id, "daily_login", "2026-06-15", 10, NOW + HOUR)
    await db_session.commit()

    assert (await plan_all(db_session, NOW)).fingerprint == known.fingerprint
    # Alice keeps it: it is on top of what the plan makes of her.
    plan = await plan_of(db_session, alice_id)
    assert said_of(plan, "veteran_1") is None and plan.total_xp == next(one for one in known.players if one.user_id == alice_id).total_xp + (40 if what == "a film" else 10)
    assert isinstance(said_of(await plan_of(db_session, alice_id, as_of=NOW + 3 * DAY), "veteran_1"), Given)


async def test_a_level_keeps_its_day_whatever_is_earned_since(db_session, players):
    """Three films paid by the former rule, that are paid again: the last of them makes the level."""
    alice = await user_of(db_session, "alice")
    alice_id = alice.id
    await watch(db_session, alice, *range(3), reference="{item}:{day}")
    await db_session.execute(update(PlaybackCompletion).values(exclusive_seconds=3600))
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == alice_id).values(xp=120))
    await db_session.commit()
    short = level_floor_xp(5) - (await plan_of(db_session, alice_id)).total_xp
    await earn(db_session, alice_id, "daily_login", "2026-01-01", short, datetime(2026, 1, 1, tzinfo=UTC))
    await db_session.commit()
    assert said_of(await plan_of(db_session, alice_id), "veteran_1").at == NOON + 2 * DAY + HOUR

    await earn(db_session, alice_id, "daily_login", "2026-06-15", 10, NOW + HOUR)
    await db_session.commit()
    assert said_of(await plan_of(db_session, alice_id), "veteran_1").at == NOON + 2 * DAY + HOUR
