"""Alone, together: the trophies that look at what the others were watching at that very moment."""
from datetime import UTC, datetime, timedelta

import pytest

from models.playback_stats import PlaybackSession
from services.portal.trophy_rules import RULES, Others, Play, load_player
from services.portal.trophy_rules._others import OtherPlay, Timeline
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_rule_helpers import a_play, player_of, value_of

# New Year's Eve, past midnight: the hours of both the ghost and the loner.
NIGHT = datetime(2026, 1, 1, 0, 30, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)


def _hers(first: float, last: float, **fields) -> Play:
    """A film by Alice from one hour of the night to another."""
    return a_play(NIGHT + HOUR * first, **{
        "ended_at": NIGHT + HOUR * last, "completed_at": NIGHT + HOUR * last, "watched_seconds": round((last - first) * 3600), **fields,
    })


def _his(first: float, last: float, **fields) -> OtherPlay:
    return OtherPlay("item-1", NIGHT + HOUR * first, NIGHT + HOUR * last, watched_seconds=round((last - first) * 3600))._replace(**fields)


@pytest.mark.parametrize("key", ["secret_ghost", "secret_lonely"])
@pytest.mark.parametrize(("theirs", "alone"), [
    ([_his(-9, -8)], 1),  # long before
    ([_his(-1, 0), _his(2, 3)], 1),  # gone when hers starts, here when it is over
    ([_his(-1, 0.1)], 0),
    ([_his(1.9, 3)], 0),
    ([_his(0.5, 0.6)], 0),
    ([_his(-9, 9), _his(-8, -7)], 0),  # begun first, and still there after another one
    ([], 0),  # nobody to be without
])
def test_nobody_else_watches_from_the_first_minute_to_the_last(key, theirs, alone):
    assert value_of(key, [_hers(0, 2)], others=Others(theirs)) == alone


@pytest.mark.parametrize("key", ["secret_ghost", "secret_lonely"])
@pytest.mark.parametrize("fields", [{"completed_at": None}, {"measured": False}, {"ended_at": None}])
def test_being_alone_takes_a_title_measured_to_its_end(key, fields):
    others = Others([_his(-9, -8)])
    assert RULES[key].read(player_of([_hers(0, 2)], others=others)).steps == (NIGHT + 2 * HOUR,)
    assert value_of(key, [_hers(0, 2, **fields)], others=others) == 0


@pytest.mark.parametrize(("theirs", "together"), [
    (_his(1, 1 + 5 / 60), 1),
    (_his(1, 1 + 4 / 60), 0),
    (_his(2, 3), 0),
    (_his(0, 2, item_id="item-2"), 0),
    (_his(0, 2, measured=False), 0),
    (_his(0, 2, watched_seconds=299), 0),  # his was paused nearly all along
    (_his(-1, 9, watched_seconds=10 * 3600 - 6900), 1),
])
def test_together_takes_five_minutes_of_the_same_title(theirs, together):
    assert value_of("secret_sync", [_hers(0, 2)], others=Others([theirs])) == together


def test_her_own_pauses_are_no_time_together():
    others = Others([_his(0, 2)])
    assert value_of("secret_sync", [_hers(0, 2, watched_seconds=299)], others=others) == 0
    assert value_of("secret_sync", [_hers(0, 2, measured=False)], others=others) == 0
    # Neither has to reach the end.
    assert RULES["secret_sync"].read(player_of([_hers(0, 1, completed_at=None)], others=others)).steps == (NIGHT + HOUR,)


def test_the_timeline_gives_those_running_and_no_other():
    plays = [_his(-9, 9), _his(-8, -7), _his(1, 1.5), _his(3, 4)]
    assert set(Timeline(plays).between(NIGHT, NIGHT + 2 * HOUR)) == {plays[0], plays[2]}


@pytest.mark.asyncio
async def test_somebody_still_watching_was_there_until_last_seen(db_session):
    """His film is on hold since before hers began: nobody else was watching."""
    alice, _ = await make_portal_user(db_session, username="alice")

    def play(name: str, started: datetime, ended: datetime | None, seen: datetime, **fields) -> PlaybackSession:
        return PlaybackSession(**{
            "session_key": f"play-{name}-{started.timestamp()}", "user_id": f"emby-{name}", "user_name": name, "item_id": f"item-{name}",
            "item_name": "Test Movie", "item_type": "Movie", "started_at": started, "ended_at": ended, "last_seen_at": seen,
            "completed_at": ended, "is_active": ended is None, "measured": True, "watched_seconds": 3600, "exclusive_seconds": 3600,
            **fields,
        })

    end = NIGHT + 2 * HOUR
    bob = play("bob", NIGHT - HOUR, None, NIGHT - MINUTE)
    db_session.add_all([play("alice", NIGHT, end, end), bob])
    await db_session.commit()

    async def alone() -> int:
        return RULES["secret_ghost"].read(await load_player(db_session, alice.id, ["secret_ghost"])).value

    assert await alone() == 1
    bob.last_seen_at = NIGHT + MINUTE
    await db_session.commit()
    assert await alone() == 0
    bob.item_type = "Audio"
    db_session.add(play("carol", NIGHT - 9 * HOUR, NIGHT - 8 * HOUR, NIGHT - 8 * HOUR))
    await db_session.commit()
    assert await alone() == 1
