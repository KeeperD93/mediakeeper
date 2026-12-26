"""A trophy that was earned is never taken back, whatever happened since.

A drawn world: the trophies the rules of today give in it are won and paid before the update. Then one thing
happens, by the services that do it. Then the plan: whatever it takes back, it takes back by mistake, but for
what is accepted below.
"""
import json
import random
from collections import Counter, defaultdict
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import delete, select, update

from models.library_title import LibraryTitle
from models.playback_stats import (
    PlaybackCompletion,
    PlaybackPauseEvent,
    PlaybackSession,
)
from models.portal.audit import AdminAuditLog
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.achievements import seed_achievements
from services.portal.admin_users_constants import ACTION_SYSTEM_TIMEZONE_CHANGED
from services.portal.admin_users_links import link_emby_accounts
from services.portal.erased_plays import note_erased_plays
from services.portal.full_recalc import plan_all
from services.portal.playback_owner import load_bearers
from services.settings import set_setting
from services.stats import (
    delete_user_stats,
    merge_user_stats,
    purge_jellystats_import,
)
from tests._full_recalc_helpers import DAY, UPDATED, WON, hold, updated
from tests._trophy_history_helpers import insert_rows, make_history
from tests._zone_correction_helpers import save_zone

LONG_AGO = datetime(2023, 1, 1, tzinfo=UTC)


# What may happen, to the plays, to the titles, to the members, to the clock.

async def nothing(db, rng, who): ...


async def an_import_taken_back(db, rng, who):
    await purge_jellystats_import(db)


async def an_import_made_again(db, rng, who):
    columns = [column for column in PlaybackSession.__table__.columns if column.key != "id"]
    rows = [dict(row._mapping) for row in await db.execute(select(*columns).where(PlaybackSession.session_key.startswith("js_")))]
    await purge_jellystats_import(db)
    await insert_rows(db, PlaybackSession, rows)


async def statistics_erased(db, rng, who):
    await delete_user_stats(db, "emby-alice")


async def plays_erased(db, rng, who):
    ids = list(await db.scalars(select(PlaybackSession.id).order_by(PlaybackSession.id)))
    erased = PlaybackSession.id.in_(rng.sample(ids, len(ids) // 5))
    await note_erased_plays(db, erased, admin_user_id=None)
    await db.execute(delete(PlaybackSession).where(erased))


async def statistics_merged(db, rng, who):
    await merge_user_stats(db, "emby-bob", "emby-alice")


async def titles_left_out(db, rng, who):
    names = f"movie {rng.randrange(1, 6)}", f"Episode {rng.randrange(1, 8)}"
    await set_setting(db, "stats.exclusions", json.dumps([{"mode": "contains", "value": name} for name in names]))


async def a_library_gone(db, rng, who):
    await db.execute(delete(LibraryTitle).where(LibraryTitle.library_id == "lib-1"))


async def _by_season(db) -> list[list[int]]:
    seasons = defaultdict(list)
    for row in await db.execute(
        select(LibraryTitle.id, LibraryTitle.series_key, LibraryTitle.season_number).where(LibraryTitle.item_type == "Episode").order_by(LibraryTitle.id)
    ):
        seasons[row.series_key, row.season_number].append(row.id)
    return list(seasons.values())


async def seasons_gone(db, rng, who):
    gone = [title for season in await _by_season(db) if rng.random() < 0.5 for title in season]
    await db.execute(delete(LibraryTitle).where(LibraryTitle.id.in_(gone)))


async def an_episode_of_each_season_gone(db, rng, who):
    await db.execute(delete(LibraryTitle).where(LibraryTitle.id.in_([rng.choice(season) for season in await _by_season(db)])))


async def titles_forgotten(db, rng, who):
    ids = [one for one in await db.scalars(select(EmbyTmdbIndex.id).order_by(EmbyTmdbIndex.id)) if rng.random() < 0.5]
    await db.execute(delete(EmbyTmdbIndex).where(EmbyTmdbIndex.id.in_(ids)))


async def titles_renamed(db, rng, who):
    await db.execute(update(EmbyTmdbIndex).values(title="Other " + EmbyTmdbIndex.title))


async def titles_identified_again(db, rng, who):
    await db.execute(update(EmbyTmdbIndex).values(production_year=2015, collection_id=None, date_created=WON + DAY))


async def another_zone(db, rng, who):
    """As the settings page does."""
    to = rng.choice(("America/New_York", "Asia/Tokyo"))
    await set_setting(db, INSTANCE_TIMEZONE_KEY, to, commit=False)
    db.add(AdminAuditLog(action=ACTION_SYSTEM_TIMEZONE_CHANGED, payload={"from": "Europe/Paris", "to": to}, created_at=WON + DAY))


async def _link(db, user_id: int, emby_id: str) -> None:
    profile_id = await db.scalar(select(UserProfile.id).where(UserProfile.user_id == user_id))
    with patch("services.portal.admin_users_links.list_emby_users", AsyncMock(return_value=[{"Id": emby_id, "Name": "Another Name"}])):
        assert (await link_emby_accounts(db, [(profile_id, emby_id)], admin_user_id=None))["linked"] == 1


async def linked_to_another_account(db, rng, who):
    await _link(db, who["alice"], "emby-alice-again")


async def an_account_no_more_shared(db, rng, who):
    await _link(db, who["dave"], "emby-dave")


async def accounts_switched_off(db, rng, who):
    away = [who["alice"], who["bob"]]
    await db.execute(update(User).where(User.id.in_(away)).values(is_active=False))
    await db.execute(update(UserProfile).where(UserProfile.user_id.in_(away)).values(account_active=False))


async def a_rival_gone_private(db, rng, who):
    await db.execute(update(UserProfile).where(UserProfile.user_id == who["bob"]).values(is_public=False))


async def a_rival_back(db, rng, who):
    await db.execute(update(UserProfile).where(UserProfile.user_id == who["bob"]).values(is_public=True))


EVENTS = {event.__name__: event for event in (
    nothing, an_import_taken_back, an_import_made_again, statistics_erased, plays_erased, statistics_merged, titles_left_out, a_library_gone,
    seasons_gone, an_episode_of_each_season_gone, titles_forgotten, titles_renamed, titles_identified_again, another_zone,
    linked_to_another_account, an_account_no_more_shared, accounts_switched_off, a_rival_gone_private, a_rival_back,
)}
# Trophies that go all the same, and why.
ACCEPTED = {
    # The XP of the plays that go to whoever keeps the account goes with them: the level is not theirs any more.
    "an_account_no_more_shared": {"veteran"},
    # TMDB says now that the film is of another year: nothing keeps what it said then.
    "titles_identified_again": {"time_traveler", "secret_classic"},
}


async def _pay_everybody(db) -> None:
    """As the collector does: a line for each title watched to the end, to whoever watched it."""
    plays = (await db.scalars(select(PlaybackSession).where(PlaybackSession.completed_at.is_not(None), ~PlaybackSession.session_key.startswith("js_")))).all()
    db.add_all(done := [PlaybackCompletion(
        session_id=play.id, user_id=play.user_id, user_name=play.user_name, item_id=play.item_id, item_type=play.item_type, item_name=play.item_name,
        runtime_seconds=5400, watched_seconds=5400, exclusive_seconds=5400, completed_at=play.completed_at,
    ) for play in plays])
    await db.flush()
    owners = {bearer: account for account, bearers in (await load_bearers(db)).items() for bearer in bearers}
    paid = Counter()
    for title in done:
        if owner := owners.get((title.user_id, title.user_name)):
            action = "watch_movie" if title.item_type == "Movie" else "watch_episode"
            db.add(XpLedger(user_id=owner, action=action, reference=f"{title.item_id}:c{title.id}", xp=30, created_at=title.completed_at))
            paid[owner] += 30
    for user_id, xp in paid.items():
        await db.execute(update(UserProfile).where(UserProfile.user_id == user_id).values(xp=xp))


async def _a_world(db, event: str, seed: int, rng: random.Random, plays: int) -> dict[str, int]:
    await seed_achievements(db)
    who = await make_history(db, seed, plays=plays)
    if event != "an_account_no_more_shared":
        await db.execute(update(UserProfile).where(UserProfile.user_id == who["carol"]).values(emby_user_id="emby-carol"))
        await db.execute(update(PlaybackSession).where(PlaybackSession.user_name == "carol").values(user_id="emby-carol"))
    if event == "linked_to_another_account":  # or her name would still claim her plays
        await db.execute(update(PlaybackSession).where(PlaybackSession.user_id == "emby-alice").values(user_name="Alice D."))
    if event == "a_rival_back":
        await a_rival_gone_private(db, rng, who)
    if seed % 2 or event.startswith("an_import"):
        share = 1 if event == "linked_to_another_account" else 0.4  # nothing else tells of an import
        ids = [one for one in await db.scalars(select(PlaybackSession.id).order_by(PlaybackSession.id)) if rng.random() < share]
        await db.execute(update(PlaybackSession).where(PlaybackSession.id.in_(ids)).values(
            session_key="js_" + PlaybackSession.session_key, measured=False, runtime_ticks=PlaybackSession.duration_ticks,
        ))
    if seed % 3 or event == "another_zone":
        await save_zone(db, "Europe/Paris", saved_at=LONG_AGO)
    await _pay_everybody(db)
    await db.commit()
    return who


async def taken_by_mistake(db, event: str, seed: int, plays: int = 300) -> list[tuple[str, str, str]]:
    """``(member, trophy, reason)``."""
    rng = random.Random(seed)
    who = await _a_world(db, event, seed, rng, plays)
    earned = {(plan.user_id, one.achievement_id): min(one.at or WON, WON) for plan in (await plan_all(db)).players for one in plan.given}
    await updated(db, at=UPDATED, history=LONG_AGO)
    for (user_id, trophy_id), at in earned.items():
        await hold(db, user_id, trophy_id, at)
    before = await plan_all(db)
    assert len(earned) > 50 and before.failed == () and not any(plan.taken for plan in before.players)

    await EVENTS[event](db, rng, who)
    await db.commit()

    plan = await plan_all(db)
    assert plan.failed == ()
    names = {user_id: name for name, user_id in who.items()}
    return [(names[one.user_id], gone.achievement_id, gone.reason.value) for one in plan.players for gone in one.taken]


@pytest.mark.parametrize("seed", [1, 2])
@pytest.mark.parametrize("event", EVENTS)
async def test_what_was_earned_stays_whatever_happened_since(db_session, event, seed):
    taken = await taken_by_mistake(db_session, event, seed)
    accepted = tuple(ACCEPTED.get(event, ()))
    assert [one for one in taken if not (accepted and one[1].startswith(accepted))] == []
