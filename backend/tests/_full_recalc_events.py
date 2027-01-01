"""What may happen in a drawn world (``_full_recalc_worlds``): to the plays, to the titles, to the members, to the clock."""
import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, patch

from sqlalchemy import delete, select, update

from models.library_title import LibraryTitle
from models.playback_stats import PlaybackSession
from models.portal.audit import AdminAuditLog
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from models.user import User
from services.backup.restore import restore_json_backup
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.admin_users_constants import (
    ACTION_SYSTEM_STREAK_PAUSE_REMOVED,
    ACTION_SYSTEM_TIMEZONE_CHANGED,
)
from services.portal.admin_users_links import link_emby_accounts
from services.portal.erased_plays import note_erased_plays
from services.portal.streak_pauses import list_pauses, remove_pause
from services.settings import set_setting
from services.stats import (
    delete_user_stats,
    merge_user_stats,
    purge_jellystats_import,
)
from tests._full_recalc_helpers import DAY, HOUR, UPDATED, WON, erase_account
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_history_helpers import TICKS, insert_rows

LONG_AGO = datetime(2023, 1, 1, tzinfo=UTC)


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


async def linked_by_mistake_then_put_right(db, rng, who):
    await _link(db, who["alice"], "emby-alice-again")
    await _link(db, who["alice"], "emby-alice")


async def a_zone_brought_by_a_backup(db, rng, who):
    """That writes no line in the journal."""
    assert (await restore_json_backup(db, {INSTANCE_TIMEZONE_KEY: rng.choice(("America/New_York", "Asia/Tokyo"))}))["settings"] == "ok"


async def pauses_taken_away(db, rng, who):
    """As their page does, one after the other."""
    for period in await list_pauses(db):
        removed = await remove_pause(db, date.fromisoformat(period["start"]))
        db.add(AdminAuditLog(action=ACTION_SYSTEM_STREAK_PAUSE_REMOVED, payload={"removed": removed}, created_at=WON + DAY))


async def an_account_erased(db, rng, who):
    """Bob had been the guest of Alice."""
    await erase_account(db, who["bob"])


async def an_account_erased_then_its_statistics(db, rng, who):
    await erase_account(db, who["bob"])
    await delete_user_stats(db, "emby-bob")


async def a_season_more_of_each_series(db, rng, who):
    """Old ones, listed with the rest by the first reading: Alice has begun them since."""
    shows = (await db.execute(select(LibraryTitle.series_id, LibraryTitle.series_key).where(LibraryTitle.item_type == "Episode").distinct())).all()
    first = {"item_type": "Episode", "season_number": 9, "missed_readings": 0, "released_at": LONG_AGO, "arrived_at": UPDATED, "library_id": "lib-1"}
    await insert_rows(db, LibraryTitle, [
        {**first, "item_id": f"{show.series_id}-9-{n}", "name": f"Late Episode {n}", "series_id": show.series_id, "series_key": show.series_key, "episode_number": n}
        for show in shows for n in (1, 2, 3)
    ])
    seen = WON + DAY
    await insert_rows(db, PlaybackSession, [{
        "session_key": f"late-{n}", "user_id": "emby-alice", "user_name": "alice", "item_id": f"{show.series_id}-9-1", "item_name": "Late Episode 1",
        "item_type": "Episode", "series_id": show.series_id, "series_name": f"Test Show {(show.series_id or 'show-11')[5:]}", "season_number": 9, "episode_number": 1,
        "started_at": seen, "last_seen_at": seen + HOUR, "ended_at": seen + HOUR, "completed_at": seen + HOUR, "watched_seconds": 3600, "measured": True,
        "is_active": False, "duration_ticks": 3600 * TICKS, "genres": "Drama", "file_name": "a.mkv",
    } for n, show in enumerate(shows)])


async def somebody_more(db, rng, who):
    """Erin comes, and an import brings what she had watched all along."""
    who["erin"] = (await make_portal_user(db, username="erin"))[0].id
    films = [f"movie-{n}" for n in range(60)]
    at = [LONG_AGO + timedelta(days=366 + rng.randrange(420), minutes=rng.randrange(1440)) for _ in range(100)]
    await insert_rows(db, PlaybackSession, [{
        "session_key": f"js_erin{n}", "user_id": "emby-erin", "user_name": "erin", "item_id": rng.choice(films), "item_name": "Test Movie", "item_type": "Movie",
        "started_at": moment, "last_seen_at": moment + HOUR, "ended_at": moment + HOUR, "watched_seconds": 1200, "measured": False, "is_active": False,
        "duration_ticks": 7200 * TICKS, "runtime_ticks": 7200 * TICKS,
    } for n, moment in enumerate(at)])


EVENTS = {event.__name__: event for event in (
    nothing, an_import_taken_back, an_import_made_again, statistics_erased, plays_erased, statistics_merged, titles_left_out, a_library_gone,
    seasons_gone, an_episode_of_each_season_gone, a_season_more_of_each_series, titles_forgotten, titles_renamed, titles_identified_again,
    another_zone, a_zone_brought_by_a_backup, pauses_taken_away, linked_to_another_account, linked_by_mistake_then_put_right,
    an_account_no_more_shared, accounts_switched_off, an_account_erased, an_account_erased_then_its_statistics, somebody_more, a_rival_gone_private,
    a_rival_back,
)}
