"""A member hears about their own progression: a trophy unlocked, a level reached."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from constants.notifications import (
    LEADERBOARD_RECAP_MONTH_SETTING,
    NOTIF_ACHIEVEMENT_UNLOCKED,
    NOTIF_LEADERBOARD_MONTH,
    NOTIF_LEADERBOARD_TOP3,
    NOTIF_LEVEL_UP,
    NOTIF_STREAK_AT_RISK,
    NOTIF_XP_BOOST_STARTED,
)
from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from models.portal.request import MediaRequest
from models.portal.xp_boost import XpBoostEvent
from models.portal.xp_ledger import XpLedger
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.progress_notifications import (
    announce_month_recap,
    announce_started_boosts,
    announce_top3_entries,
    warn_streaks_about_to_break,
)
from services.portal.xp import grant_xp, xp_for_level
from services.settings import get_setting, set_setting
from tests._portal_profile_helpers import make_portal_user

# The cheapest real unlock: one request is all "requester_1" asks for.
FIRST_REQUEST_TROPHY = "requester_1"


async def _bell(db_session, user_id: int, kind: str) -> list[MKNotification]:
    rows = await db_session.execute(
        select(MKNotification)
        .where(MKNotification.user_id == user_id, MKNotification.type == kind)
        .order_by(MKNotification.id)
    )
    return list(rows.scalars().all())


async def _player_with_one_request(db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    await seed_achievements(db_session)
    db_session.add(
        MediaRequest(
            user_id=user.id, tmdb_id=12345, media_type="movie", title="Test Movie"
        )
    )
    await db_session.commit()
    return user


@pytest.mark.asyncio
async def test_an_unlocked_trophy_lands_on_the_bell(db_session):
    user = await _player_with_one_request(db_session)

    unlocked = await check_all_achievements(db_session, user.id)

    assert FIRST_REQUEST_TROPHY in {u["achievement_id"] for u in unlocked}
    rows = await _bell(db_session, user.id, NOTIF_ACHIEVEMENT_UNLOCKED)
    assert len(rows) == 1
    # The name is a key, read in the reader's language when the bell shows it.
    assert rows[0].payload["name_key"].startswith("portal.achievements.")


@pytest.mark.asyncio
async def test_the_trophy_row_remembers_it_was_told(db_session):
    user = await _player_with_one_request(db_session)

    await check_all_achievements(db_session, user.id)

    row = (
        await db_session.execute(
            select(UserAchievement).where(
                UserAchievement.user_id == user.id,
                UserAchievement.achievement_id == FIRST_REQUEST_TROPHY,
            )
        )
    ).scalar_one()
    assert row.notified is True


@pytest.mark.asyncio
async def test_a_second_pass_does_not_tell_them_twice(db_session):
    user = await _player_with_one_request(db_session)

    await check_all_achievements(db_session, user.id)
    await check_all_achievements(db_session, user.id)

    assert len(await _bell(db_session, user.id, NOTIF_ACHIEVEMENT_UNLOCKED)) == 1


@pytest.mark.asyncio
async def test_a_trophy_the_bell_never_heard_of_is_caught_up(db_session):
    """A run that breaks after an unlock leaves a trophy announced to nobody.

    Reproduced by putting the row back the way such a run would leave it:
    unlocked, not announced, nothing on the bell. The next run must catch it,
    though it grants nothing new of its own.
    """
    user = await _player_with_one_request(db_session)
    await check_all_achievements(db_session, user.id)
    row = (
        await db_session.execute(
            select(UserAchievement).where(
                UserAchievement.user_id == user.id,
                UserAchievement.achievement_id == FIRST_REQUEST_TROPHY,
            )
        )
    ).scalar_one()
    row.notified = False
    for stale in await _bell(db_session, user.id, NOTIF_ACHIEVEMENT_UNLOCKED):
        await db_session.delete(stale)
    await db_session.commit()

    await check_all_achievements(db_session, user.id)

    assert len(await _bell(db_session, user.id, NOTIF_ACHIEVEMENT_UNLOCKED)) == 1


@pytest.mark.asyncio
async def test_a_trophy_still_to_win_says_nothing(db_session):
    user = await _player_with_one_request(db_session)

    await check_all_achievements(db_session, user.id)

    told = {
        row.payload["name_key"]
        for row in await _bell(db_session, user.id, NOTIF_ACHIEVEMENT_UNLOCKED)
    }
    # One request unlocks the first tier alone; the tiers above it are rows in
    # progress, and a row in progress is not an unlock.
    assert len(told) == 1


@pytest.mark.asyncio
async def test_a_new_level_lands_on_the_bell(db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")

    granted = await grant_xp(
        db_session, user.id, "request_created", "probe", xp_override=xp_for_level(2)
    )

    assert granted is not None and granted["leveled_up"] is True
    rows = await _bell(db_session, user.id, NOTIF_LEVEL_UP)
    assert len(rows) == 1
    assert rows[0].payload == {"level": 2}


@pytest.mark.asyncio
async def test_xp_that_changes_no_level_says_nothing(db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")

    granted = await grant_xp(db_session, user.id, "request_created", "probe", xp_override=5)

    assert granted is not None and granted["leveled_up"] is False
    assert await _bell(db_session, user.id, NOTIF_LEVEL_UP) == []


def _boost(**over) -> XpBoostEvent:
    """A boost whose window is open right now, unless the test says otherwise."""
    now = datetime.now(timezone.utc)
    fields = {
        "name": "Test Boost",
        "multiplier": 2.0,
        "starts_at": now - timedelta(hours=1),
        "ends_at": now + timedelta(hours=1),
        "enabled": True,
    }
    return XpBoostEvent(**{**fields, **over})


@pytest.mark.asyncio
async def test_a_boost_that_just_opened_is_announced_to_the_players(db_session):
    alice, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    bob, _ = await make_portal_user(db_session, username="bob", display_name="Bob")
    db_session.add(_boost())
    await db_session.commit()

    assert await announce_started_boosts(db_session) == 1

    for player in (alice, bob):
        rows = await _bell(db_session, player.id, NOTIF_XP_BOOST_STARTED)
        assert len(rows) == 1
        payload = dict(rows[0].payload)
        # A phone that wakes up after the end is not told a boost is running.
        assert datetime.fromisoformat(payload.pop("ends_at")) > datetime.now(timezone.utc)
        assert payload == {"name": "Test Boost", "multiplier": 2.0}


@pytest.mark.asyncio
async def test_the_next_pass_says_nothing_more(db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    db_session.add(_boost())
    await db_session.commit()

    await announce_started_boosts(db_session)
    assert await announce_started_boosts(db_session) == 0

    assert len(await _bell(db_session, user.id, NOTIF_XP_BOOST_STARTED)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "over",
    [
        {"starts_at": datetime.now(timezone.utc) + timedelta(days=1)},
        {
            "starts_at": datetime.now(timezone.utc) - timedelta(days=2),
            "ends_at": datetime.now(timezone.utc) - timedelta(days=1),
        },
        {"enabled": False},
        {"action_filter": "complete_series,request_approved"},
        {"title_criteria": {"libraries": ["a-library-that-is-gone"]}},
    ],
    ids=[
        "not-started-yet", "window-already-closed", "switched-off", "nothing-earns", "no-library",
    ],
)
async def test_a_boost_nobody_is_in_says_nothing(db_session, over):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    db_session.add(_boost(**over))
    await db_session.commit()

    assert await announce_started_boosts(db_session) == 0
    assert await _bell(db_session, user.id, NOTIF_XP_BOOST_STARTED) == []


@pytest.mark.asyncio
async def test_a_boost_is_announced_once_it_has_something_to_pay(db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    boost = _boost(action_filter="complete_series")
    db_session.add(boost)
    await db_session.commit()
    await announce_started_boosts(db_session)

    boost.action_filter = "complete_series,watch_movie"
    await db_session.commit()

    assert await announce_started_boosts(db_session) == 1
    assert len(await _bell(db_session, user.id, NOTIF_XP_BOOST_STARTED)) == 1


@pytest.mark.asyncio
async def test_an_account_that_earns_nothing_hears_nothing(db_session):
    # No media server account behind it: it earns no XP, so a boost is no news.
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", emby_user_id=None
    )
    db_session.add(_boost())
    await db_session.commit()

    await announce_started_boosts(db_session)

    assert await _bell(db_session, user.id, NOTIF_XP_BOOST_STARTED) == []


async def _player_with_xp(db_session, username: str, xp: int, *, at: datetime | None = None):
    """A ranked player: an account that earns, and activity XP to its name."""
    user, _ = await make_portal_user(db_session, username=username, display_name=username)
    db_session.add(
        XpLedger(
            user_id=user.id,
            action="request_created",
            reference=f"{username}-{xp}",
            xp=xp,
            created_at=at or datetime.now(timezone.utc),
        )
    )
    await db_session.commit()
    return user


@pytest.mark.asyncio
async def test_the_month_top_three_hear_it_and_the_fourth_does_not(db_session):
    players = [
        await _player_with_xp(db_session, name, xp)
        for name, xp in (("alice", 400), ("bob", 300), ("carol", 200), ("dave", 100))
    ]

    assert await announce_top3_entries(db_session) == 3

    for rank, player in enumerate(players[:3], start=1):
        rows = await _bell(db_session, player.id, NOTIF_LEADERBOARD_TOP3)
        assert len(rows) == 1
        assert rows[0].payload == {"rank": rank}
    assert await _bell(db_session, players[3].id, NOTIF_LEADERBOARD_TOP3) == []


@pytest.mark.asyncio
async def test_standing_in_the_top_three_is_told_once_a_month(db_session):
    player = await _player_with_xp(db_session, "alice", 400)

    await announce_top3_entries(db_session)
    assert await announce_top3_entries(db_session) == 0

    assert len(await _bell(db_session, player.id, NOTIF_LEADERBOARD_TOP3)) == 1


@pytest.mark.asyncio
async def test_the_very_first_pass_hands_out_no_recap_of_a_month_nobody_was_ranked_in(db_session):
    last_month = datetime.now(timezone.utc).replace(day=1) - timedelta(days=5)
    player = await _player_with_xp(db_session, "alice", 400, at=last_month)

    assert await announce_month_recap(db_session) == 0

    assert await _bell(db_session, player.id, NOTIF_LEADERBOARD_MONTH) == []
    # The month then closing is taken as done, so the next turn is the first.
    assert await get_setting(db_session, LEADERBOARD_RECAP_MONTH_SETTING) != ""


@pytest.mark.asyncio
async def test_the_recap_of_a_closed_month_names_the_rank_and_the_xp(db_session):
    last_month = datetime.now(timezone.utc).replace(day=1) - timedelta(days=5)
    alice = await _player_with_xp(db_session, "alice", 400, at=last_month)
    bob = await _player_with_xp(db_session, "bob", 300, at=last_month)
    # An instance that has already sent one, for the month before the closed one.
    await set_setting(db_session, LEADERBOARD_RECAP_MONTH_SETTING, "1999-01")

    assert await announce_month_recap(db_session) == 2

    assert (await _bell(db_session, alice.id, NOTIF_LEADERBOARD_MONTH))[0].payload == {
        "rank": 1,
        "xp": 400,
    }
    assert (await _bell(db_session, bob.id, NOTIF_LEADERBOARD_MONTH))[0].payload == {
        "rank": 2,
        "xp": 300,
    }


@pytest.mark.asyncio
async def test_the_recap_goes_out_once_for_a_month(db_session):
    last_month = datetime.now(timezone.utc).replace(day=1) - timedelta(days=5)
    player = await _player_with_xp(db_session, "alice", 400, at=last_month)
    await set_setting(db_session, LEADERBOARD_RECAP_MONTH_SETTING, "1999-01")

    await announce_month_recap(db_session)
    assert await announce_month_recap(db_session) == 0

    assert len(await _bell(db_session, player.id, NOTIF_LEADERBOARD_MONTH)) == 1


@pytest.mark.asyncio
async def test_a_month_already_done_is_not_ranked_again(db_session, monkeypatch):
    """The stored month answers before anybody is ranked: an hour with nothing
    to say must not walk the ledger of a whole month to find that out."""
    from services.portal import progress_notifications as module

    closed = (datetime.now(timezone.utc).replace(day=1) - timedelta(days=5)).strftime("%Y-%m")
    await set_setting(db_session, LEADERBOARD_RECAP_MONTH_SETTING, closed)

    async def _refuses_to_rank(*_args, **_kwargs):
        raise AssertionError("the ranking was computed")

    monkeypatch.setattr(module, "activity_xp_by_user", _refuses_to_rank)

    assert await announce_month_recap(db_session) == 0


@pytest.mark.asyncio
async def test_this_month_activity_is_not_last_month_ranking(db_session):
    player = await _player_with_xp(db_session, "alice", 400)
    await set_setting(db_session, LEADERBOARD_RECAP_MONTH_SETTING, "1999-01")

    await announce_month_recap(db_session)

    assert await _bell(db_session, player.id, NOTIF_LEADERBOARD_MONTH) == []


def _zone_where_local_hour_is(hour: int):
    """A real zone whose clock reads ``hour`` right now, so the evening window
    is exercised through the instance's own setting rather than a frozen clock."""
    from zoneinfo import ZoneInfo

    shift = (hour - datetime.now(timezone.utc).hour) % 24
    # ``Etc/GMT-5`` is UTC+5: the sign reads the other way round there.
    name = f"Etc/GMT-{shift}" if shift <= 14 else f"Etc/GMT+{24 - shift}"
    return name, ZoneInfo(name)


async def _player_who_watched(
    db_session, username: str, zone, days_ago: list[int], *, asked: bool = True
):
    """A player with a day of watching behind them for each of ``days_ago``.

    The warning is off until a member asks for it, so ``asked`` writes that
    choice: a test that leaves it out is testing the default, not the rule.
    """
    user, profile = await make_portal_user(
        db_session, username=username, display_name=username
    )
    now_local = datetime.now(zone)
    for back in days_ago:
        # Midday of that day, local: far from any midnight the zone could move.
        day = (now_local - timedelta(days=back)).replace(hour=12, minute=0, second=0, microsecond=0)
        started = day.astimezone(timezone.utc)
        db_session.add(
            PlaybackSession(
                session_key=f"{username}-{back}",
                user_id=profile.emby_user_id,
                user_name=username,
                item_id=f"item-{back}",
                item_name="Test Movie",
                item_type="Movie",
                library_name="Movies",
                started_at=started,
                last_seen_at=started + timedelta(minutes=45),
                ended_at=started + timedelta(minutes=45),
                is_active=False,
                watched_seconds=2700,
                watched_by_hour={started.strftime("%Y-%m-%dT%H"): 2700},
            )
        )
    if asked:
        db_session.add(
            UserNotificationSettings(
                user_id=user.id, situations={NOTIF_STREAK_AT_RISK: True}
            )
        )
    await db_session.commit()
    return user


@pytest.mark.asyncio
async def test_nobody_is_warned_who_never_asked_to_be(db_session):
    name, zone = _zone_where_local_hour_is(21)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, name)
    player = await _player_who_watched(db_session, "alice", zone, [1, 2, 3], asked=False)

    assert await warn_streaks_about_to_break(db_session) == 0
    assert await _bell(db_session, player.id, NOTIF_STREAK_AT_RISK) == []


@pytest.mark.asyncio
async def test_a_run_of_days_at_stake_is_told_in_the_evening(db_session):
    name, zone = _zone_where_local_hour_is(21)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, name)
    player = await _player_who_watched(db_session, "alice", zone, [1, 2, 3])

    assert await warn_streaks_about_to_break(db_session) == 1

    rows = await _bell(db_session, player.id, NOTIF_STREAK_AT_RISK)
    assert len(rows) == 1
    assert rows[0].payload["days"] == 3
    left = datetime.fromisoformat(rows[0].payload["until"]) - datetime.now(timezone.utc)
    # Until midnight, on the clock of the instance: the run is over then.
    assert timedelta(0) < left <= timedelta(hours=3)


@pytest.mark.asyncio
async def test_nothing_is_said_before_the_evening(db_session):
    name, zone = _zone_where_local_hour_is(10)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, name)
    player = await _player_who_watched(db_session, "alice", zone, [1, 2, 3])

    assert await warn_streaks_about_to_break(db_session) == 0
    assert await _bell(db_session, player.id, NOTIF_STREAK_AT_RISK) == []


@pytest.mark.asyncio
async def test_a_day_already_watched_is_no_run_at_stake(db_session):
    name, zone = _zone_where_local_hour_is(21)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, name)
    player = await _player_who_watched(db_session, "alice", zone, [0, 1, 2, 3])

    assert await warn_streaks_about_to_break(db_session) == 0
    assert await _bell(db_session, player.id, NOTIF_STREAK_AT_RISK) == []


@pytest.mark.asyncio
async def test_a_run_too_short_to_be_worth_saving_says_nothing(db_session):
    name, zone = _zone_where_local_hour_is(21)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, name)
    player = await _player_who_watched(db_session, "alice", zone, [1, 2])

    assert await warn_streaks_about_to_break(db_session) == 0
    assert await _bell(db_session, player.id, NOTIF_STREAK_AT_RISK) == []


@pytest.mark.asyncio
async def test_the_warning_goes_out_once_a_day(db_session):
    name, zone = _zone_where_local_hour_is(21)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, name)
    player = await _player_who_watched(db_session, "alice", zone, [1, 2, 3])

    await warn_streaks_about_to_break(db_session)
    assert await warn_streaks_about_to_break(db_session) == 0

    assert len(await _bell(db_session, player.id, NOTIF_STREAK_AT_RISK)) == 1
