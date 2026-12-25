"""What a member finished is kept with their account, by the check that follows a play."""
import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Delete

from constants.libraries import SETTLED_READINGS
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache, PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.finished_series import FinishedSeries
from models.portal.profile import UserProfile
from models.user import User
from services.portal import finished_series
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.admin_debug import (
    admin_lock_achievement,
    admin_reset_achievement_for_all,
)
from services.portal.finished_series import keep_finished
from services.portal.gdpr import _collect_full_user_data
from services.portal.trophy_rules import load_player
from services.settings import set_setting
from services.stats_aggregator.users_admin import delete_user_stats, merge_user_stats
from services.title_evidence import plain
from services.watchlist_scanner import _state as scan
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres, somebody_waits
from tests._trophy_inventory_helpers import DAY, HOUR, SECOND, held_episode, shelve

TROPHY, SEASON_TROPHY = "completionist_2", "season_binge_2"
RULES_OF_SERIES = ("series_completed", "season_binge")


@pytest.fixture
async def alice(db_session) -> int:
    user, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    now = datetime.now(UTC)
    db_session.add(LibraryCache(
        lib_id="shows", name="Shows", collection_type="tvshows", listed_at=now, updated_at=now,
        complete_readings=SETTLED_READINGS, quiet_readings=SETTLED_READINGS,
    ))
    # One nobody watched, listed for long: the shelves are never empty.
    await shelve(db_session, held_episode(1, series="On The Shelf"))
    await db_session.commit()
    return user.id


def _season(series: str, count: int = 3) -> list[LibraryTitle]:
    return [held_episode(n, series=series, name=f"{series} {n}") for n in range(1, count + 1)]


async def _watches(db, titles: list[LibraryTitle], start: datetime, who: str = "alice") -> None:
    """All of them in a row, an hour apart."""
    for n, title in enumerate(titles):
        at = start + n * HOUR
        db.add(PlaybackSession(
            session_key=f"{who}-{title.item_id}", user_id=f"emby-{who}", user_name=who, item_id=title.item_id, item_name=title.name,
            item_type="Episode", series_id=title.series_id, series_name=title.series_key.title(), season_number=title.season_number,
            episode_number=title.episode_number, duration_ticks=title.runtime_ticks, started_at=at, last_seen_at=at + HOUR / 2,
            ended_at=at + HOUR / 2, completed_at=at + HOUR / 2, is_active=False,
        ))
    await db.commit()


async def _is_removed(db, series: str) -> None:
    """Gone for more than seven days."""
    await db.execute(delete(LibraryTitle).where(LibraryTitle.series_key == plain(series)))
    await db.commit()


async def _progress(db, user_id: int, trophy: str = TROPHY) -> int:
    await check_all_achievements(db, user_id)
    return await db.scalar(select(UserAchievement.progress).where(
        UserAchievement.user_id == user_id, UserAchievement.achievement_id == trophy,
    ))


async def _kept(db) -> dict[tuple[str, int], list[str]]:
    rows = await db.execute(select(FinishedSeries.series_key, FinishedSeries.season_number, FinishedSeries.plays))
    return {(key, season): plays for key, season, plays in rows}


@pytest.mark.parametrize("trophy", [TROPHY, SEASON_TROPHY])
async def test_series_finished_and_removed_one_after_the_other_add_up(db_session, alice, trophy):
    """Five series in five months, each removed a month after: the tier of five is reached."""
    now = datetime.now(UTC)
    reached = []
    for month in range(5):
        series = f"Test Series {month}"
        await shelve(db_session, *_season(series))
        await _watches(db_session, _season(series), now - (300 - 30 * month) * DAY)
        reached.append(await _progress(db_session, alice, trophy))
        await _is_removed(db_session, series)
    assert reached == [1, 2, 3, 4, 5]
    held = select(UserAchievement.unlocked).where(UserAchievement.user_id == alice, UserAchievement.achievement_id == trophy)
    assert await db_session.scalar(held) is True


async def test_what_the_rule_does_not_count_is_not_kept(db_session, alice):
    """One not finished, one that has just arrived, and any while a library is not known yet."""
    now = datetime.now(UTC)
    finished, started = _season("Finished"), _season("Started")
    fresh = [held_episode(n, series="Fresh", arrived_at=now - DAY) for n in (1, 2, 3)]
    await shelve(db_session, *finished, *started, *fresh)
    await _watches(db_session, [*finished, *started[:2], *fresh], now - DAY)
    await db_session.execute(update(LibraryCache).values(complete_readings=3))
    await db_session.commit()
    await check_all_achievements(db_session, alice)
    assert await _kept(db_session) == {}

    await db_session.execute(update(LibraryCache).values(complete_readings=SETTLED_READINGS))
    await db_session.commit()
    await check_all_achievements(db_session, alice)
    assert (await _kept(db_session)).keys() == {("finished", 0), ("finished", 1)}


async def test_it_is_written_once_and_again_only_when_its_plays_changed(db_session, alice, monkeypatch):
    titles = _season("Test Series")
    await shelve(db_session, *titles)
    await _watches(db_session, titles, datetime.now(UTC) - 30 * DAY)
    await check_all_achievements(db_session, alice)
    rows = select(FinishedSeries.id, FinishedSeries.kept_at, FinishedSeries.series_name).order_by(FinishedSeries.id)
    first = (await db_session.execute(rows)).all()
    assert [row.series_name for row in first] == ["Testseries", "Testseries"]
    with monkeypatch.context() as patched:
        patched.setattr(finished_series, "insert_into", None)
        await check_all_achievements(db_session, alice)
    assert (await db_session.execute(rows)).all() == first

    # She watches the first one again, and an admin erases the play that proved it.
    again = datetime.now(UTC) - 29 * DAY
    db_session.add(PlaybackSession(
        session_key="again", user_id="emby-alice", user_name="alice", item_id=titles[0].item_id, item_name=titles[0].name,
        item_type="Episode", series_id="testseries", series_name="Testseries", season_number=1, episode_number=1,
        started_at=again, last_seen_at=again, ended_at=again, completed_at=again, is_active=False,
    ))
    await db_session.execute(delete(PlaybackSession).where(PlaybackSession.session_key == "alice-testseries-1-1"))
    await db_session.commit()
    await check_all_achievements(db_session, alice)
    assert "again" in (await _kept(db_session))["testseries", 0]
    await _is_removed(db_session, "Test Series")
    assert await _progress(db_session, alice) == 1


async def test_one_found_under_another_name_is_kept_under_that_name_only(db_session, alice):
    """Then made again and watched again, it is still one: only its last name says so."""
    titles = _season("Test Series")
    await shelve(db_session, *titles)
    await _watches(db_session, titles, datetime.now(UTC) - 90 * DAY)
    await check_all_achievements(db_session, alice)

    await db_session.execute(update(LibraryTitle).where(LibraryTitle.series_key == "testseries").values(series_key="renamed"))
    await db_session.commit()
    await check_all_achievements(db_session, alice)
    assert (await _kept(db_session)).keys() == {("renamed", 0), ("renamed", 1)}

    await _is_removed(db_session, "Renamed")
    again = [held_episode(n, series="Renamed", series_id="again", item_id=f"again-{n}", name=f"Episode {n}", runtime_ticks=n * SECOND) for n in (1, 2, 3)]
    await shelve(db_session, *again)
    await _watches(db_session, again, datetime.now(UTC) - 30 * DAY)
    assert await _progress(db_session, alice) == await _progress(db_session, alice, SEASON_TROPHY) == 1


async def test_a_season_watched_since_is_kept_with_the_others(db_session, alice, monkeypatch):
    """Left alone on the shelf and identified as another series, it would else pass for a second one."""
    monkeypatch.setattr(scan, "_cache", {"series": [], "told": [7, 8], "told_at": datetime.now(UTC).timestamp()})
    monkeypatch.setattr(scan, "_written_at", None)
    for season in (1, 2):
        titles = [held_episode(n, season, tmdb_id=7, name=f"Story {season} {n}") for n in (1, 2, 3)]
        await shelve(db_session, *titles)
        await _watches(db_session, titles, datetime.now(UTC) - (200 - 50 * season) * DAY)
        await check_all_achievements(db_session, alice)
    assert len((await _kept(db_session))["tmdb:7", 0]) == 6

    await db_session.execute(delete(LibraryTitle).where(LibraryTitle.season_number == 1, LibraryTitle.series_key == "testseries"))
    await db_session.execute(update(LibraryTitle).where(LibraryTitle.tmdb_id == 7).values(tmdb_id=8))
    await db_session.commit()
    assert await _progress(db_session, alice) == 1
    assert {key for key in await _kept(db_session) if not key[1]} == {("tmdb:8", 0)}


async def test_two_the_libraries_hold_are_both_kept(db_session, alice):
    """The same files under two names, which the rule counts for two: neither takes the place of the other."""
    first = _season("Test Series")
    copies = [
        held_episode(n, series="Another Name", item_id=f"copy-{n}", name=title.name, runtime_ticks=title.runtime_ticks)
        for n, title in enumerate(first, start=1)
    ]
    for days, titles in ((90, first), (30, copies)):
        await shelve(db_session, *titles)
        await _watches(db_session, titles, datetime.now(UTC) - days * DAY)
        await check_all_achievements(db_session, alice)
    assert {key for key in await _kept(db_session) if not key[1]} == {("testseries", 0), ("anothername", 0)}


async def test_what_is_left_of_a_series_stands_for_it_once_the_rest_is_erased(db_session, alice):
    """Its second season is gone, and an admin erased a play of it: the first one is still finished."""
    first, second = _season("Test Series"), [held_episode(n, 2) for n in (1, 2, 3)]
    await shelve(db_session, *first, *second)
    await _watches(db_session, [*first, *second], datetime.now(UTC) - 30 * DAY)
    await check_all_achievements(db_session, alice)
    assert len((await _kept(db_session))["testseries", 0]) == 6

    await db_session.execute(delete(LibraryTitle).where(LibraryTitle.season_number == 2))
    await db_session.execute(delete(PlaybackSession).where(PlaybackSession.session_key == "alice-testseries-2-1"))
    await db_session.commit()
    await check_all_achievements(db_session, alice)
    assert len((await _kept(db_session))["testseries", 0]) == 3
    await _is_removed(db_session, "Test Series")
    assert await _progress(db_session, alice) == 1


@pytest.mark.parametrize("withdrawn", ["erased", "left out", "of somebody else"])
async def test_what_an_admin_takes_away_counts_no_more(db_session, alice, withdrawn):
    """Without a word to say here: the plays that prove the series are asked for each time."""
    titles = _season("Test Series")
    await shelve(db_session, *titles)
    await _watches(db_session, titles, datetime.now(UTC) - 30 * DAY)
    assert await _progress(db_session, alice) == 1
    await _is_removed(db_session, "Test Series")
    assert await _progress(db_session, alice) == 1

    if withdrawn == "erased":
        await db_session.execute(delete(PlaybackSession).where(PlaybackSession.session_key == "alice-testseries-1-2"))
    elif withdrawn == "left out":
        await set_setting(db_session, "stats.exclusions", '[{"mode": "exact", "value": "Test Series 2"}]')
    else:
        await db_session.execute(update(UserProfile).where(UserProfile.user_id == alice).values(emby_user_id="emby-other"))
        await make_portal_user(db_session, username="bob", emby_user_id="emby-alice")
    await db_session.commit()
    assert await _progress(db_session, alice) == 0
    if withdrawn == "left out":  # Put back, they all count again.
        await set_setting(db_session, "stats.exclusions", "[]")
        assert await _progress(db_session, alice) == 1


async def test_a_trophy_an_admin_takes_back_is_earned_from_scratch(db_session, alice):
    """From her alone, then from everybody, one trophy at a time."""
    bob = (await make_portal_user(db_session, username="bob"))[0].id
    titles = _season("Test Series")
    await shelve(db_session, *titles)
    for who, user_id in (("alice", alice), ("bob", bob)):
        await _watches(db_session, titles, datetime.now(UTC) - 30 * DAY, who)
        await check_all_achievements(db_session, user_id)
    await _is_removed(db_session, "Test Series")

    await admin_lock_achievement(db_session, alice, "completionist_1")
    await admin_lock_achievement(db_session, alice, "movie_buff_1")
    kept = select(FinishedSeries.user_id, FinishedSeries.season_number)
    assert {tuple(row) for row in await db_session.execute(kept)} == {(alice, 1), (bob, 1), (bob, 0)}
    assert await _progress(db_session, alice) == 0
    assert await _progress(db_session, alice, SEASON_TROPHY) == 1

    await admin_reset_achievement_for_all(db_session, "season_binge_1")
    assert {tuple(row) for row in await db_session.execute(kept)} == {(bob, 0)}


async def test_it_leaves_with_the_account_and_shows_in_the_export(db_session, alice):
    titles = _season("Test Series", 4)
    await shelve(db_session, *titles)
    await _watches(db_session, titles, datetime.now(UTC) - 30 * DAY)
    await check_all_achievements(db_session, alice)
    user, profile = await db_session.get(User, alice), await db_session.scalar(select(UserProfile).where(UserProfile.user_id == alice))
    exported = (await _collect_full_user_data(db_session, user, profile))["finished_series"]
    assert {(one["series"], one["season"], one["episodes_watched"]) for one in exported} == {
        ("Testseries", None, 4), ("Testseries", 1, 4),
    }
    assert all(datetime.fromisoformat(one["kept_at"]) for one in exported)

    await db_session.delete(user)
    await db_session.commit()
    assert await _kept(db_session) == {}


async def test_it_leaves_with_the_statistics_an_admin_erases(db_session, alice):
    """Hers alone: the list of what she finished says what she watched."""
    bob = (await make_portal_user(db_session, username="bob"))[0].id
    titles = _season("Test Series")
    await shelve(db_session, *titles)
    for who, user_id in (("alice", alice), ("bob", bob)):
        await _watches(db_session, titles, datetime.now(UTC) - 30 * DAY, who)
        await check_all_achievements(db_session, user_id)
    await delete_user_stats(db_session, "emby-alice")
    assert set(await db_session.scalars(select(FinishedSeries.user_id))) == {bob}


@pytest.mark.parametrize("both", [False, True])
async def test_it_follows_the_plays_to_the_player_they_are_merged_into(db_session, alice, both):
    bob = (await make_portal_user(db_session, username="bob"))[0].id
    titles = _season("Test Series")
    await shelve(db_session, *titles)
    for who, user_id in (("alice", alice), ("bob", bob))[:1 + both]:
        await _watches(db_session, titles, datetime.now(UTC) - 30 * DAY, who)
        await check_all_achievements(db_session, user_id)
    kept = len((await db_session.scalars(select(FinishedSeries).where(FinishedSeries.user_id == alice))).all())
    assert kept

    await merge_user_stats(db_session, "emby-alice", "emby-bob")
    assert list(await db_session.scalars(select(FinishedSeries.user_id))) == [bob] * kept


async def test_it_goes_with_plays_merged_into_a_player_without_an_account(db_session, alice):
    titles = _season("Test Series")
    await shelve(db_session, *titles)
    await _watches(db_session, titles, datetime.now(UTC) - 30 * DAY, "alice")
    await check_all_achievements(db_session, alice)

    await merge_user_stats(db_session, "emby-alice", "emby-nobody")
    assert (await db_session.scalars(select(FinishedSeries))).all() == []


async def _finished_long_ago(db, *members: int, emby_id: str = "emby-alice") -> None:
    """Alice saw a series whole under this id, a check counted it, and it left the library."""
    titles = _season("Test Series")
    await shelve(db, *titles)
    await _watches(db, titles, datetime.now(UTC) - 30 * DAY)
    await db.execute(update(PlaybackSession).values(user_id=emby_id))
    await db.commit()
    for member in members:
        await check_all_achievements(db, member)
    await _is_removed(db, "Test Series")


async def test_a_season_found_under_another_number_leaves_the_whole_series_alone(db_session, alice):
    """Its only season: nothing asked today whether all of it was finished."""
    titles = [held_episode(n, series="Test Series", tmdb_id=7) for n in (1, 2, 3)]
    await shelve(db_session, *titles)
    await _watches(db_session, titles, datetime.now(UTC) - 30 * DAY)
    for tmdb_id, rules in ((7, RULES_OF_SERIES), (8, ("season_binge",))):
        await db_session.execute(update(LibraryTitle).where(LibraryTitle.series_key == "testseries").values(tmdb_id=tmdb_id))
        await db_session.commit()
        await keep_finished(db_session, alice, await load_player(db_session, alice, rules), rules)
        await db_session.commit()
    kept = await db_session.execute(select(FinishedSeries.series_key, FinishedSeries.season_number))
    assert {tuple(row) for row in kept} == {("tmdb:7", 0), ("tmdb:8", 1)}


async def test_it_stays_with_a_member_whose_two_players_are_merged(db_session, alice):
    """The media server installed again gave her another id. Her account still bears the first one: her plays are hers by
    their name, before and after."""
    await _finished_long_ago(db_session, alice)
    await _watches(db_session, _season("Another Test Series", 1), datetime.now(UTC) - DAY)
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.item_name == "Another Test Series 1").values(user_id="emby-anew"))
    await db_session.commit()
    assert await _progress(db_session, alice) == 1
    assert await merge_user_stats(db_session, "emby-alice", "emby-anew") == 3
    assert await _progress(db_session, alice) == 1


async def test_it_follows_the_plays_to_the_account_in_use(db_session, alice):
    """Older versions left two accounts on one player: the plays are those of the one that is not switched off."""
    ids = [(await make_portal_user(db_session, username=name, emby_user_id="emby-bob"))[0].id for name in ("formerbob", "bob")]
    await db_session.execute(update(User).where(User.id == ids[0]).values(is_active=False))
    await _finished_long_ago(db_session, alice)
    await merge_user_stats(db_session, "emby-alice", "emby-bob")
    assert set(await db_session.scalars(select(FinishedSeries.user_id))) == {ids[1]}


@pytest.mark.parametrize(("erased", "left"), [("emby-alice", 0), ("emby-anew", 1)])
async def test_only_what_the_plays_erased_proved_goes_with_them(db_session, alice, erased, left):
    """Linked to her new id since, she still has the plays of the former one, by her name."""
    await _finished_long_ago(db_session, alice)
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == alice).values(emby_user_id="emby-anew"))
    await _watches(db_session, _season("Another Test Series", 1), datetime.now(UTC) - DAY)
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.item_name == "Another Test Series 1").values(user_id="emby-anew"))
    await db_session.commit()
    await delete_user_stats(db_session, erased)
    assert bool((await db_session.scalars(select(FinishedSeries))).all()) is bool(left)
    assert await _progress(db_session, alice) == left


@needs_postgres
async def test_merged_twice_at_once_it_is_not_lost(db_session, alice):
    """Two clicks: the second one moves nothing, and must not take back what the first one gave."""
    bob = (await make_portal_user(db_session, username="bob"))[0].id
    await _finished_long_ago(db_session, alice)
    kept = len((await db_session.scalars(select(FinishedSeries))).all())

    async def merge() -> int:
        async with AsyncSession(db_session.bind) as db:
            return await merge_user_stats(db, "emby-alice", "emby-bob")
    assert sorted(await asyncio.wait_for(asyncio.gather(merge(), merge()), timeout=20)) == [0, 3]
    assert list(await db_session.scalars(select(FinishedSeries.user_id))) == [bob] * kept


@needs_postgres
async def test_an_account_erased_while_a_series_is_kept_under_another_number(db_session, alice):
    """The former row goes, then the new one names the account: whoever comes second waits."""
    titles = [held_episode(n, series="Test Series", tmdb_id=7) for n in (1, 2, 3)]
    await shelve(db_session, *titles)
    await _watches(db_session, titles, datetime.now(UTC) - 30 * DAY)
    await keep_finished(db_session, alice, await load_player(db_session, alice, RULES_OF_SERIES), RULES_OF_SERIES)
    await db_session.execute(update(LibraryTitle).where(LibraryTitle.series_key == "testseries").values(tmdb_id=8))
    await db_session.commit()
    is_replaced = asyncio.Event()

    class Slow(AsyncSession):
        async def execute(self, statement, *more, **options):
            answer = await super().execute(statement, *more, **options)
            if isinstance(statement, Delete):
                is_replaced.set()
                await somebody_waits(db_session.bind)
            return answer

    async def keep() -> None:
        async with Slow(db_session.bind) as db:
            await keep_finished(db, alice, await load_player(db, alice, RULES_OF_SERIES), RULES_OF_SERIES)
            await db.commit()

    async def erase() -> None:
        await is_replaced.wait()
        async with AsyncSession(db_session.bind) as db:
            await db.execute(delete(User).where(User.id == alice))
            await db.commit()

    await asyncio.wait_for(asyncio.gather(keep(), erase()), timeout=20)
    assert await _kept(db_session) == {}


@needs_postgres
async def test_two_checks_at_once_keep_a_series_once(db_session, alice):
    """Each has read that nothing is kept before the other writes."""
    for series in ("Test Series", "Another Test Series"):
        await shelve(db_session, *_season(series))
        await _watches(db_session, _season(series), datetime.now(UTC) - 30 * DAY)

    async def check(ready: asyncio.Barrier) -> None:
        async with AsyncSession(db_session.bind) as db:
            player = await load_player(db, alice, RULES_OF_SERIES)
            await ready.wait()
            await keep_finished(db, alice, player, RULES_OF_SERIES)
            await asyncio.sleep(0.05)
            await db.commit()

    ready = asyncio.Barrier(3)
    await asyncio.wait_for(asyncio.gather(*(check(ready) for _ in range(3))), timeout=20)
    assert len(await _kept(db_session)) == 4
    assert await _progress(db_session, alice) == 2
