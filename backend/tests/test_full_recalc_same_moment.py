"""Asked again about the moment of the simulation, the plan is the same: what goes on on the media server
meanwhile must not have the administrator begin again."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from constants.full_recalc import KeptBecause, TakenBecause
from models.playback_stats import (
    PlaybackCompletion,
    PlaybackPauseEvent,
    PlaybackSession,
)
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.user import User
from services.portal.achievements import check_all_achievements
from services.portal.achievements_required import asked_by, required_trophies
from services.portal.full_recalc import Given, plan_all
from services.portal.xp import level_floor_xp
from tests._full_recalc_helpers import (
    DAY,
    HOUR,
    MINUTE,
    NOW,
    earn,
    hold,
    plan_of,
    said_of,
    two_players,
    updated,
    user_of,
)
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_loss_helpers import NOON, watch
from tests._watch_measurement_helpers import emby_session, poll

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


@pytest.mark.parametrize("who", ["a newcomer", "a member of long ago", "a member who finishes a first film"])
async def test_somebody_who_first_watches_after_changes_nothing_of_it(db_session, players, who):
    """An account is made for whoever plays, and the ranking has one more to show: a Master then asks for more."""
    alice, there_by_then = players["alice"], NOW - DAY
    for trophy_id in asked_by("meta_master_community", required_trophies(True)):
        await hold(db_session, alice, trophy_id, there_by_then)
    known = await plan_all(db_session, NOW)
    assert "meta_master_community" in {one.achievement_id for one in known.players[0].given}

    bob, name = players["bob"], "bob"
    if who == "a newcomer":
        name = "dana"
        bob = (await make_portal_user(db_session, username=name))[0].id
        await db_session.execute(update(User).where(User.id == bob).values(created_at=NOW + 5 * MINUTE))
    if "film" in who:
        await watch(db_session, await user_of(db_session, name), 98)  # the day after
        await db_session.execute(update(PlaybackCompletion).values(exclusive_seconds=3600))
    else:
        db_session.add(_play(name, NOW + 5 * MINUTE, NOW + HOUR, seconds=3000, over=True))
        await earn(db_session, bob, "daily_login", "2026-06-15", 10, NOW + 5 * MINUTE)
    await db_session.commit()

    again = await plan_all(db_session, NOW)
    assert (again.fingerprint, again.players[0]) == (known.fingerprint, known.players[0])
    later = await plan_all(db_session, NOW + 2 * DAY)
    assert len(later.players) == len(known.players) + (who == "a newcomer")
    assert "meta_master_community" not in {one.achievement_id for one in later.players[0].given}


async def test_a_check_that_gives_what_the_plan_was_to_give_changes_nothing_of_it(db_session, players):
    """The first one of a member since the update, that a play sets off: it gives their past, dated of today."""
    alice = await user_of(db_session, "alice")
    alice_id, now = alice.id, datetime.now(UTC)
    await updated(db_session, at=now - 16 * DAY)
    await watch(db_session, alice, *range(12))
    known = await plan_all(db_session, now)
    before = known.players[0]
    assert len(before.given) > 3 and before.redated == ()

    assert await check_all_achievements(db_session, alice_id)

    again = await plan_all(db_session, now)
    after = again.players[0]
    assert len(after.redated) > 3 and again.fingerprint == known.fingerprint
    assert (after.xp_after, after.level_after) == (before.xp_after, before.level_after)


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


TENTH = {"item": "TENTH", "runtime_s": 6000}


async def _nine_films_and_a_tenth(db, alice: int, until: datetime, minutes: int = 95) -> None:
    """The real collector follows the tenth, of a hundred minutes: it counts as watched before the end, and goes on."""
    await db.execute(update(UserProfile).where(UserProfile.user_id == alice).values(emby_user_id="EMBY-1"))
    await db.commit()
    await watch(db, await user_of(db, "alice"), *range(9), emby_id="EMBY-1")
    for minute in range(minutes + 1):
        at = until - (minutes - minute) * MINUTE
        await poll(db, at, emby_session(at=at, position_s=60 * minute, **TENTH))


@pytest.mark.parametrize("paused", [timedelta(seconds=1), 5 * MINUTE, 30 * MINUTE], ids=["stopped a moment later", "paused when asked", "about to be given up"])
async def test_a_play_closed_since_bears_an_end_of_before(db_session, players, paused):
    """Its end is the last moment it really played, whatever was asked in between."""
    last = NOW - paused
    await _nine_films_and_a_tenth(db_session, players["alice"], last)
    if paused > MINUTE:
        for at in (last + MINUTE, NOW - MINUTE / 60):
            await poll(db_session, at, emby_session(at=at, position_s=5700, paused=True, **TENTH))
    known = await plan_all(db_session, NOW)

    await poll(db_session, NOW + 3 * MINUTE)

    play = await db_session.scalar(select(PlaybackSession).where(PlaybackSession.item_id == "TENTH").execution_options(populate_existing=True))
    assert play.ended_at.replace(tzinfo=UTC) == last
    assert (await plan_all(db_session, NOW)).fingerprint == known.fingerprint
    assert isinstance(said_of(await plan_of(db_session, players["alice"], as_of=NOW + HOUR), "movie_buff_1"), Given)


async def test_a_play_given_up_since_was_a_doubt_when_asked(db_session, players):
    """A film paused half way may go on to its end: it still counts as one that may, once it is closed."""
    alice, last = players["alice"], NOW - 5 * MINUTE
    await _nine_films_and_a_tenth(db_session, alice, last, minutes=50)
    await poll(db_session, NOW - MINUTE, emby_session(at=NOW - MINUTE, position_s=3000, paused=True, **TENTH))
    await hold(db_session, alice, "movie_buff_1")
    known = await plan_all(db_session, NOW)
    await poll(db_session, NOW + 3 * MINUTE)
    assert await plan_all(db_session, NOW) == known
    assert said_of(await plan_of(db_session, alice), "movie_buff_1").reason is KeptBecause.MAY_HAVE_COUNTED
    assert said_of(await plan_of(db_session, alice, as_of=NOW + HOUR), "movie_buff_1").reason is TakenBecause.FILMS


async def test_what_has_just_been_watched_is_not_told_as_lost(db_session, players):
    """The check that followed the tenth film, ten minutes ago, gave the trophy and counted ten towards the next one."""
    alice = players["alice"]
    await _nine_films_and_a_tenth(db_session, alice, NOW - 11 * MINUTE)
    await poll(db_session, NOW - 10 * MINUTE)
    await hold(db_session, alice, "movie_buff_1", NOW - 10 * MINUTE)
    for trophy_id, shown in (("movie_buff_2", 10), ("movie_buff_3", 11)):
        db_session.add(UserAchievement(user_id=alice, achievement_id=trophy_id, progress=shown, unlocked=False))
    await db_session.commit()
    plan = await plan_of(db_session, alice)
    assert (said_of(plan, "movie_buff_1"), plan.lower) == (None, {"movie_buff_3": (11, 10)})


async def test_what_somebody_else_still_watches_is_told_once_it_is_over(db_session, players):
    """Bob never pauses, and closes the film an hour after the moment asked about: he had not been seen to watch it then."""
    db_session.add_all([
        _play("alice", NOW - HOUR, NOW - 35 * MINUTE, seconds=25 * 60, over=True), _play("bob", NOW - HOUR, NOW, seconds=3600, over=False),
    ])
    await db_session.commit()
    known = await plan_all(db_session, NOW)

    since = {"ended_at": NOW + HOUR, "last_seen_at": NOW + HOUR, "watched_seconds": 7200}
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.user_name == "bob").values(**since))
    await db_session.commit()

    assert await plan_all(db_session, NOW) == known
    assert said_of(await plan_of(db_session, players["alice"]), "secret_sync") is None
    assert isinstance(said_of(await plan_of(db_session, players["alice"], as_of=NOW + DAY), "secret_sync"), Given)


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
