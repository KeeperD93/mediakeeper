"""What happens to players who earned their trophies in good faith, from the first play to the plan."""
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, update

from constants.full_recalc import KeptBecause, TakenBecause
from models.playback_stats import LibraryCache, PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.audit import AdminAuditLog
from models.portal.chat import ChatMessage, ChatRoom
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.event import MKEvent, MKEventInvitation, MKEventMessage
from models.portal.profile import UserProfile
from models.portal.xp_boost import XpBoostEvent
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal import full_recalc
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.admin_debug import admin_lock_achievement, admin_unlock_achievement
from services.portal.admin_users_constants import ACTION_DEBUG_WATCH_XP_RECALC_PLAYER
from services.portal.full_recalc import (
    Given,
    Kept,
    PlayerPlan,
    Redated,
    Taken,
    plan_all,
)
from services.portal.gdpr_erased import _identity_keys
from services.portal.xp import achievement_xp_reference, level_floor_xp
from services.settings import set_setting
from services.stats import delete_user_stats, purge_jellystats_import
from tests._full_recalc_helpers import DAY, HOUR, UPDATED, earn, hold, updated, write
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import POSTGRES
from tests._trophy_loss_helpers import watch
from tests._zone_correction_helpers import save_zone

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)
WON = UPDATED - 30 * DAY


@pytest.fixture
async def players(db_session) -> dict[str, int]:
    await seed_achievements(db_session)
    ids = {name: (await make_portal_user(db_session, username=name))[0].id for name in ("alice", "bob")}
    await updated(db_session)
    return ids


async def plan_of(db, user_id: int, **options) -> PlayerPlan:
    plan = await plan_all(db, NOW, **options)
    assert plan.failed == ()
    return next(one for one in plan.players if one.user_id == user_id)


def _of(plan: PlayerPlan, trophy_id: str):
    """What the plan says of one trophy."""
    return next((one for one in (*plan.given, *plan.redated, *plan.taken, *plan.kept) if one.achievement_id == trophy_id), None)


async def _alice(db) -> User:
    return await db.scalar(select(User).where(User.username == "alice"))


async def _of_a_known_length(db) -> None:
    """Two hours: an hour of it is not the end."""
    await db.execute(update(PlaybackSession).values(duration_ticks=72_000_000_000, runtime_ticks=72_000_000_000))
    await db.commit()


async def test_a_film_begun_was_enough_and_is_no_more(db_session, players):
    alice = await _alice(db_session)
    await watch(db_session, alice, *range(10), to_the_end=False)
    await watch(db_session, alice, 20, 21)
    await _of_a_known_length(db_session)
    await hold(db_session, alice.id, "movie_buff_1", WON)

    plan = await plan_of(db_session, players["alice"])

    assert _of(plan, "movie_buff_1") == Taken("movie_buff_1", 2, 10, TakenBecause.FILMS, 20)


async def test_nothing_goes_without_the_mark_of_an_update(db_session, players):
    """A new installation, or one recalculated already: its trophies were won by these rules."""
    await set_setting(db_session, "portal.recalc_awaited_since", "")
    await hold(db_session, players["alice"], "movie_buff_1", WON)
    plan = await plan_of(db_session, players["alice"])
    assert plan.taken == () and _of(plan, "movie_buff_1") == Kept("movie_buff_1", KeptBecause.ALREADY_RECALCULATED)


async def test_the_check_that_followed_the_update_is_put_right(db_session, players):
    """One play is enough for a past of twenty films to be given the day of today, twice its worth."""
    alice = await _alice(db_session)
    await updated(db_session, at=datetime.now(UTC) - HOUR)
    await watch(db_session, alice, *range(10))
    now = datetime.now(UTC)
    db_session.add(XpBoostEvent(name="Test bonus", multiplier=2.0, starts_at=now - DAY, ends_at=now + DAY, enabled=True))
    await db_session.commit()
    alice_id = alice.id
    assert "movie_buff_1" in {one["achievement_id"] for one in await check_all_achievements(db_session, alice_id)}

    plan = next(one for one in (await plan_all(db_session)).players if one.user_id == alice_id)

    moved = _of(plan, "movie_buff_1")
    assert isinstance(moved, Redated) and (moved.at, moved.xp_moves) == (datetime(2026, 3, 19, 13, tzinfo=UTC), -20)
    await write(db_session, await plan_all(db_session))
    assert await db_session.scalar(select(XpLedger.xp).where(XpLedger.reference == achievement_xp_reference("movie_buff_1"))) == 20


async def test_a_trophy_dated_from_before_the_ledger_pays_no_older_film(db_session, players):
    """Its row would be the first of the ledger, and every film since then due."""
    alice = await _alice(db_session)
    await updated(db_session, history=datetime(2026, 4, 1, tzinfo=UTC))
    await watch(db_session, alice, *range(12))
    await db_session.execute(update(XpLedger).values(created_at=datetime(2026, 4, 2, tzinfo=UTC)))
    await db_session.commit()

    await write(db_session, await plan_all(db_session, NOW))

    assert await db_session.scalar(select(func.min(XpLedger.created_at))) is not None
    assert all(one.is_empty for one in (await plan_all(db_session, NOW)).players)


@pytest.mark.parametrize("fate", ["switched off", "private", "erased"])
async def test_a_rival_who_left_takes_no_podium_along(db_session, players, fate):
    for month in range(1, 13):
        at = datetime(2025, month, 15, tzinfo=UTC)
        await earn(db_session, players["alice"], "daily_login", f"a{month}", 100, at)
        await earn(db_session, players["bob"], "daily_login", f"b{month}", 40, at)
    for trophy_id in ("competitor_6", "secret_king"):
        await hold(db_session, players["alice"], trophy_id, WON)
    bob = UserProfile.user_id == players["bob"]
    if fate == "switched off":
        await db_session.execute(update(UserProfile).where(bob).values(account_active=False))
    elif fate == "private":
        await db_session.execute(update(UserProfile).where(bob).values(is_public=False))
    else:
        await db_session.delete(await db_session.get(User, players["bob"]))
        for key in _identity_keys("emby-bob", "bob"):
            await set_setting(db_session, key, "1")
    await db_session.commit()

    plan = await plan_of(db_session, players["alice"])

    assert _of(plan, "competitor_6").reason is KeptBecause.RANKING_CHANGED_SINCE
    assert _of(plan, "secret_king").reason is KeptBecause.WON_OTHERWISE


async def test_what_an_admin_gave_stays_even_from_before_the_journal(db_session, players):
    alice = players["alice"]
    await admin_unlock_achievement(db_session, alice, "movie_buff_2")
    await db_session.execute(update(UserAchievement).values(unlocked_at=WON))
    await hold(db_session, alice, "movie_buff_3", WON, paid=False)  # the first versions wrote nothing of it

    plan = await plan_of(db_session, alice)

    assert _of(plan, "movie_buff_2").reason is KeptBecause.GIFT
    assert _of(plan, "movie_buff_3").reason is KeptBecause.NO_XP_ROW


async def test_a_trophy_taken_by_hand_and_proved_is_given_back_and_not_paid_twice(db_session, players):
    alice = await _alice(db_session)
    await watch(db_session, alice, *range(10))
    await hold(db_session, alice.id, "movie_buff_1", WON)
    await admin_lock_achievement(db_session, players["alice"], "movie_buff_1")

    plan = await plan_all(db_session, NOW)

    assert _of(plan.players[0], "movie_buff_1") == Given("movie_buff_1", datetime(2026, 3, 19, 13, tzinfo=UTC), 0)
    await write(db_session, plan)  # a second row would be refused, and everybody's with it


@pytest.mark.parametrize("gone", ["import", "statistics"])
async def test_plays_erased_since_leave_what_they_gave(db_session, players, gone):
    alice = await _alice(db_session)
    await watch(db_session, alice, *range(10), to_the_end=False, item="js-{n}")
    await db_session.execute(update(PlaybackSession).values(session_key="js_" + PlaybackSession.session_key))
    await _of_a_known_length(db_session)
    await hold(db_session, alice.id, "movie_buff_1", WON)
    assert isinstance(_of(await plan_of(db_session, players["alice"]), "movie_buff_1"), Taken)

    if gone == "import":
        await purge_jellystats_import(db_session)
    else:
        await delete_user_stats(db_session, "emby-alice")

    assert _of(await plan_of(db_session, players["alice"]), "movie_buff_1").reason is KeptBecause.PLAYS_ERASED


async def test_the_watch_xp_made_again_before_still_tells_what_was_lost(db_session, players):
    """That tool took the row of the lost play away, and its journal alone keeps it."""
    alice = players["alice"]
    await hold(db_session, alice, "movie_buff_1", WON)
    lost = {"action": "watch_movie", "reference": "film-9:2026-01-10", "xp": 10, "created_at": "2026-01-10T13:00:00+00:00"}
    assert isinstance(_of(await plan_of(db_session, alice), "movie_buff_1"), Taken)

    db_session.add(AdminAuditLog(target_user_id=alice, action=ACTION_DEBUG_WATCH_XP_RECALC_PLAYER, payload={"undo": {"deleted": [lost], "inserted": []}}))
    await db_session.commit()
    assert _of(await plan_of(db_session, alice), "movie_buff_1").reason is KeptBecause.PLAYS_LOST

    # Paid under another name since, the film is still there: nothing was lost.
    await watch(db_session, await _alice(db_session), 0, item="film-9")
    await db_session.execute(update(AdminAuditLog).values(payload={"undo": {"deleted": [{**lost, "reference": "film-9:2026-03-10", "created_at": "2026-03-10T13:00:00+00:00"}]}}))
    await db_session.commit()
    assert isinstance(_of(await plan_of(db_session, alice), "movie_buff_1"), Taken)


async def test_a_play_given_to_somebody_else_casts_the_same_doubt(db_session, players):
    """In the journal as in the ledger: Bob holds the film Alice was paid for."""
    await watch(db_session, await db_session.scalar(select(User).where(User.username == "bob")), 0, item="film-9")
    await hold(db_session, players["bob"], "movie_buff_1", WON)
    row = {"action": "watch_movie", "reference": "film-9:2026-03-10", "xp": 10, "created_at": "2026-03-10T13:00:00+00:00"}
    db_session.add(AdminAuditLog(target_user_id=players["alice"], action=ACTION_DEBUG_WATCH_XP_RECALC_PLAYER, payload={"undo": {"deleted": [row]}}))
    await db_session.commit()
    assert _of(await plan_of(db_session, players["bob"]), "movie_buff_1").reason is KeptBecause.PLAYS_LOST

    # Paid for it as well, that same day: his play came from nobody.
    db_session.add(AdminAuditLog(target_user_id=players["bob"], action=ACTION_DEBUG_WATCH_XP_RECALC_PLAYER, payload={"undo": {"deleted": [row]}}))
    await db_session.commit()
    assert isinstance(_of(await plan_of(db_session, players["bob"]), "movie_buff_1"), Taken)


async def test_the_titles_an_admin_left_out_since_still_keep_a_trophy(db_session, players):
    alice = await _alice(db_session)
    await watch(db_session, alice, *range(10))
    await hold(db_session, alice.id, "movie_buff_1", WON)
    await set_setting(db_session, "stats.exclusions", '[{"mode": "contains", "value": "Movie"}]')
    assert _of(await plan_of(db_session, players["alice"]), "movie_buff_1").reason is KeptBecause.MAY_HAVE_COUNTED


async def test_a_night_trophy_of_the_wrong_clock_goes_even_won_since_the_update(db_session, players):
    """New York, no time zone chosen: an evening passed for a night. Then it is chosen."""
    alice = await _alice(db_session)
    await watch(db_session, alice, *range(10))  # at noon
    await hold(db_session, alice.id, "all_nighter_1", UPDATED + HOUR)
    await hold(db_session, alice.id, "movie_buff_2", UPDATED + HOUR)
    await save_zone(db_session, "America/New_York", saved_at=UPDATED + DAY)
    plan = await plan_of(db_session, players["alice"])
    assert _of(plan, "all_nighter_1").reason is TakenBecause.NIGHTS
    assert _of(plan, "movie_buff_2").reason is KeptBecause.WON_WITH_THESE_RULES


async def test_a_guest_who_erased_their_account_leaves_a_message(db_session, players):
    alice = players["alice"]

    async def evening(n: int, *, message: bool = False, refused: bool = False, status: str = "done") -> None:
        opened = WON - n * DAY
        event = MKEvent(creator_user_id=alice, title="Test Night", tmdb_ids=[], scheduled_at=opened, status=status, room_opened_at=opened)
        db_session.add(event)
        await db_session.flush()
        if message:
            db_session.add(MKEventMessage(event_id=event.id, user_id=None, content="Hello"))
        if refused:
            db_session.add(MKEventInvitation(event_id=event.id, user_id=players["bob"], status="declined", responded_at=opened + HOUR))
        await db_session.commit()

    await evening(1)
    await evening(2, message=True, status="cancelled")
    await hold(db_session, alice, "organizer_1", WON)
    assert _of(await plan_of(db_session, alice), "organizer_1") == Taken("organizer_1", 0, 1, TakenBecause.EVENINGS, 20)
    await evening(3, refused=True)
    assert _of(await plan_of(db_session, alice), "organizer_1").reason is KeptBecause.MAY_HAVE_COUNTED
    await hold(db_session, alice, "organizer_2", WON)
    for n in range(4, 8):
        await evening(n, message=True)
    assert _of(await plan_of(db_session, alice), "organizer_2").reason is KeptBecause.MAY_HAVE_COUNTED


async def test_a_ghost_without_a_date_is_given_all_the_same(db_session, players):
    """Two members share an account of the media server: no day is certain. The next check would give it anyway,
    with a bell and the wrong day."""
    alice = await _alice(db_session)
    await watch(db_session, await db_session.scalar(select(User).where(User.username == "bob")), -50)
    night = datetime(2026, 5, 1, 2, tzinfo=UTC)
    db_session.add(PlaybackSession(
        session_key="night", user_id="emby-alice", user_name="alice", item_id="film-n", item_name="Test Movie", item_type="Movie", started_at=night,
        last_seen_at=night + HOUR, ended_at=night + HOUR, completed_at=night + HOUR, measured=True, watched_seconds=3600, is_active=False,
    ))
    carol, _ = await make_portal_user(db_session, username="carol", emby_user_id="emby-bob")
    await db_session.commit()
    assert _of(await plan_of(db_session, alice.id), "secret_ghost") == Given("secret_ghost", None, 40)


async def test_nobody_is_ranked_on_a_title_paid_by_mistake(db_session, players):
    """Bob watched two minutes, that the former rule paid: once gone, Alice plays alone, and is asked for less."""
    await earn(db_session, players["alice"], "daily_login", "2026-03-10", 10, datetime(2026, 3, 10, 13, tzinfo=UTC))
    await earn(db_session, players["bob"], "watch_movie", "film-x:2026-03-10", 10, datetime(2026, 3, 10, 13, tzinfo=UTC))
    await db_session.commit()
    async with full_recalc._context.one_state(db_session):
        ctx = await full_recalc._context.build_context(db_session, NOW)
    assert ctx.ranked == {players["alice"]}


async def test_the_months_are_ranked_on_the_xp_made_again(db_session, players):
    """Bob was first for a film he only began. Alice is given the month, and he keeps what the ranking said then."""
    march = datetime(2026, 3, 10, 13, tzinfo=UTC)
    for name, xp in (("alice", 40), ("bob", 10)):
        await earn(db_session, players[name], "daily_login", name, xp, march)
    await earn(db_session, players["bob"], "watch_movie", "film-x:2026-03-10", 100, march)
    await hold(db_session, players["bob"], "competitor_4", WON)
    assert _of(await plan_of(db_session, players["alice"]), "competitor_4") == Given("competitor_4", datetime(2026, 4, 1, tzinfo=UTC), 220)
    assert _of(await plan_of(db_session, players["bob"]), "competitor_4").reason is KeptBecause.FORMER_RANKING


async def test_a_level_is_dated_by_the_gains_that_are_left(db_session, players):
    """All of them, and no other: the films of before the recalculation that go, the trophies it gives."""
    alice = players["alice"]
    for n in range(10):
        at = datetime(2026, 3, 10, 12, tzinfo=UTC) + n * DAY
        db_session.add(PlaybackSession(
            session_key=f"p{n}", user_id="emby-alice", user_name="alice", item_id=f"film-{n}", item_name="Test Movie", item_type="Movie",
            started_at=at, last_seen_at=at + HOUR, ended_at=at + HOUR, completed_at=at + HOUR, is_active=False, duration_ticks=36_000_000_000,
        ))
    await earn(db_session, alice, "watch_movie", "film-0:2026-03-10", 50, datetime(2026, 3, 10, 13, tzinfo=UTC))
    await db_session.commit()
    given = (await plan_of(db_session, alice)).given
    assert "movie_buff_1" in {one.achievement_id for one in given} and all(one.at for one in given)
    short = level_floor_xp(5) - sum(one.xp for one in given)
    await earn(db_session, alice, "daily_login", "2026-01-01", short, datetime(2026, 1, 1, tzinfo=UTC))
    await db_session.commit()

    plan = await plan_of(db_session, alice)

    assert _of(plan, "veteran_1").at == max(one.at for one in given)
    assert (plan.xp_after, plan.level_after) == (level_floor_xp(5) + 20, 5)


async def test_a_title_equipped_goes_with_its_trophy(db_session, players):
    await hold(db_session, players["alice"], "movie_buff_5", WON)
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == players["alice"]).values(
        selected_title="portal.titles.projectionist", selected_badges=["movie_buff_5"],
    ))
    await db_session.commit()
    assert (await plan_of(db_session, players["alice"])).decorations == {"selected_title": None, "selected_badges": None}


async def test_what_is_playing_gives_nothing_yet_and_takes_nothing(db_session, players):
    alice = players["alice"]
    await watch(db_session, await _alice(db_session), *range(9))
    db_session.add(PlaybackSession(
        session_key="now", user_id="emby-alice", user_name="alice", item_id="film-now", item_name="Test Movie", item_type="Movie",
        started_at=NOW - HOUR, last_seen_at=NOW, ended_at=None, completed_at=NOW - HOUR / 2, is_active=True,
    ))
    await db_session.commit()
    assert _of(await plan_of(db_session, alice), "movie_buff_1") is None
    await hold(db_session, alice, "movie_buff_1", WON)
    assert _of(await plan_of(db_session, alice), "movie_buff_1").reason is KeptBecause.MAY_HAVE_COUNTED
    # The same moment asked about once it has ended, given up at that: still running, then.
    known = await plan_all(db_session, NOW)
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.session_key == "now").values(
        ended_at=NOW + HOUR, completed_at=None, duration_ticks=72_000_000_000,
    ))
    await db_session.commit()
    assert _of(await plan_of(db_session, alice), "movie_buff_1").reason is KeptBecause.MAY_HAVE_COUNTED
    assert (await plan_all(db_session, NOW)).fingerprint == known.fingerprint


async def test_what_began_since_the_moment_asked_about_is_not_there_yet(db_session, players):
    alice = players["alice"]
    await watch(db_session, await _alice(db_session), *range(9))
    await hold(db_session, alice, "movie_buff_1", WON)
    known = await plan_all(db_session, NOW)
    assert isinstance(_of(await plan_of(db_session, alice), "movie_buff_1"), Taken)
    db_session.add(PlaybackSession(
        session_key="later", user_id="emby-alice", user_name="alice", item_id="film-later", item_name="Test Movie", item_type="Movie",
        started_at=NOW + HOUR, last_seen_at=NOW + 2 * HOUR, ended_at=NOW + 2 * HOUR, completed_at=NOW + 2 * HOUR,
    ))
    await db_session.commit()
    assert isinstance(_of(await plan_of(db_session, alice), "movie_buff_1"), Taken)
    assert (await plan_all(db_session, NOW)).fingerprint == known.fingerprint


async def test_a_series_that_libraries_do_not_tell_of_is_not_reviewed(db_session, players):
    await hold(db_session, players["alice"], "completionist_1", WON)
    await hold(db_session, players["alice"], "season_binge_1", None)
    db_session.add(LibraryCache(lib_id="shows", name="Test Shows", collection_type="tvshows", complete_readings=1))
    await db_session.commit()
    plan = await plan_of(db_session, players["alice"])
    assert plan.not_reviewed == ("completionist_1",)
    assert _of(plan, "season_binge_1").reason is KeptBecause.UNDATED


async def test_a_progress_shown_higher_than_what_is_found_is_told(db_session, players):
    alice = await _alice(db_session)
    await watch(db_session, alice, 0, 1)
    db_session.add_all([
        UserAchievement(user_id=alice.id, achievement_id="movie_buff_1", progress=8, unlocked=False, notified=False),
        UserAchievement(user_id=alice.id, achievement_id="regular_2", progress=6, unlocked=False, notified=False),  # a run falls on its own
    ])
    await db_session.commit()
    assert (await plan_of(db_session, players["alice"])).lower == {"movie_buff_1": (8, 2)}


async def test_a_tier_that_asks_for_more_than_it_did_goes_and_says_so(db_session, players):
    """How far the player was when it was won tells what was enough then."""
    last = max((d for d in ACHIEVEMENT_DEFS if d["condition_type"] == "marathon_hours"), key=lambda d: d["threshold"])
    enough, alice = last["threshold"] // 2, players["alice"]
    for n in range(enough):
        at = WON - (n + 1) * DAY
        db_session.add(PlaybackSession(
            session_key=f"p{n}", user_id="emby-alice", user_name="alice", item_id="film-1", item_name="Test Movie", item_type="Movie", started_at=at,
            last_seen_at=at + 9 * HOUR, ended_at=at + 9 * HOUR, is_active=False, measured=True, duration_ticks=36_000_000_000, watched_seconds=9 * 3600,
            exclusive_seconds=9 * 3600, watched_by_hour={(at + h * HOUR).strftime("%Y-%m-%dT%H"): 3600 for h in range(9)},
        ))
    await hold(db_session, alice, last["id"], WON)
    await db_session.execute(update(UserAchievement).values(progress=enough))
    await db_session.commit()
    assert _of(await plan_of(db_session, alice), last["id"]) == Taken(last["id"], enough, last["threshold"], TakenBecause.MORE_IS_ASKED, last["xp_reward"])


async def test_messages_that_got_old_take_no_tier_back(db_session, players):
    """The chat erases them, and one that was deleted counts no more: neither says the tier was won by mistake."""
    alice = players["alice"]
    tiers = [d["id"] for d in ACHIEVEMENT_DEFS if d["condition_type"] == "chat_messages"]
    for tier in tiers[:-1]:
        await hold(db_session, alice, tier, WON)
    room = ChatRoom(type="public", name="Test Room")
    db_session.add_all([room, UserAchievement(user_id=alice, achievement_id=tiers[-1], progress=300, unlocked=False, notified=False)])
    await db_session.flush()
    db_session.add_all(ChatMessage(room_id=room.id, user_id=alice, content="Hello", deleted=gone) for gone in (True, False))
    await db_session.commit()
    plan = await plan_of(db_session, alice)
    assert {one.achievement_id: one.reason for one in plan.kept if one.achievement_id in tiers} == dict.fromkeys(tiers[:-1], KeptBecause.PROOF_GONE)
    assert not plan.taken and not plan.lower


async def test_the_series_still_to_be_found_are_told(db_session, players):
    db_session.add_all(PlaybackSession(
        session_key=f"e{n}", user_id="emby-alice", user_name="alice", item_id=f"e{n}", item_name=f"Story {n}", item_type="Episode", series_name=name,
        series_id=series_id, season_number=1, episode_number=n, started_at=WON, ended_at=WON + HOUR, completed_at=WON + HOUR, is_active=False,
    ) for n, (name, series_id) in enumerate((("Lost Series", None), ("Lost Séries", None), ("Known Series", "s1"))))
    db_session.add(EmbyTmdbIndex(emby_item_id="s1", tmdb_id=7, media_type="tv", title="Known Series"))
    await db_session.commit()
    assert (await plan_of(db_session, players["alice"])).series_to_find == {"lostseries"}


async def test_what_an_admin_means_to_leave_stays_and_counts(db_session, players):
    """Alone, the box does not change what the plan is known by."""
    alice = players["alice"]
    for trophy_id in ("movie_buff_1", "serial_fan_1", "secret_first_play", "photogenic_1", "titled_1"):
        await hold(db_session, alice, trophy_id, WON)
    await hold(db_session, alice, "collector_1", WON)
    without, with_it = await plan_of(db_session, alice), await plan_of(db_session, alice, keep=[(alice, "movie_buff_1"), (alice, "serial_fan_1")])
    assert {one.achievement_id for one in without.taken} == {"movie_buff_1", "serial_fan_1", "collector_1"}
    assert with_it.taken == () and _of(with_it, "movie_buff_1").reason is KeptBecause.GIFT


async def test_the_print_moves_with_what_is_written_and_not_with_a_date(db_session, players):
    alice = await _alice(db_session)
    await watch(db_session, alice, *range(10))
    first = await plan_all(db_session, NOW)
    given = _of(first.players[0], "movie_buff_1")
    assert given.at is not None
    # A gain without its play: no date is certain any more.
    await earn(db_session, players["alice"], "daily_login", "2026-01-01", 0, WON - 300 * DAY)
    db_session.add(AdminAuditLog(target_user_id=players["alice"], action=ACTION_DEBUG_WATCH_XP_RECALC_PLAYER, payload={"undo": {"deleted": [
        {"action": "watch_movie", "reference": "gone:2025-01-10", "xp": 10, "created_at": "2025-01-10T13:00:00+00:00"}]}}))
    await db_session.commit()
    undated = await plan_all(db_session, NOW)
    assert _of(undated.players[0], "movie_buff_1").at is None and undated.fingerprint == first.fingerprint

    await hold(db_session, players["bob"], "movie_buff_1", WON)
    assert (await plan_all(db_session, NOW)).fingerprint != first.fingerprint
    assert (await plan_all(db_session, NOW, keep=[(players["bob"], "movie_buff_1")])).fingerprint == first.fingerprint


async def test_a_player_whose_plan_breaks_stops_nobody(db_session, players, monkeypatch):
    real, told = full_recalc._plan.plan_player, []

    async def breaks(db, ctx, user_id):
        if user_id == players["alice"]:
            await db.execute(select(func.no_such_function()))
        return await real(db, ctx, user_id)

    monkeypatch.setattr(full_recalc._plan, "plan_player", breaks)
    plan = await plan_all(db_session, NOW, progress=lambda done, total: told.append((done, total)))
    assert plan.failed == (players["alice"],) and [one.user_id for one in plan.players] == [players["bob"]]
    assert told == [(1, 2), (2, 2)]


@pytest.mark.skipif(not POSTGRES, reason="SQLite has one connection, and no such transaction")
async def test_the_whole_plan_is_made_on_one_state_and_cannot_write(db_session, players):
    async with full_recalc._context.one_state(db_session):
        assert await db_session.scalar(select(func.current_setting("transaction_isolation"))) == "repeatable read"
        assert await db_session.scalar(select(func.current_setting("transaction_read_only"))) == "on"
