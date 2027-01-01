"""The trophies of whole seasons and series, on the libraries the hourly pass lists and what the server does to them."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select, update

from constants.playback import TICKS_PER_SECOND
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache, PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.trophy_rules import RULES, load_player
from services.settings import set_setting
from services.watchlist_scanner import _state as scan
from tests._library_inventory_helpers import (
    HOUR,
    START,
    MediaServer,
    episode,
    film,
    read,
)
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_inventory_helpers import as_known_for_long

DAY = timedelta(days=1)
WHOLE_SERIES, WHOLE_SEASONS = "series_completed", "season_binge"


@pytest.fixture
async def alice(db_session) -> int:
    user, _ = await make_portal_user(db_session, username="alice")
    return user.id


TOLD = list(range(1, 1000))


@pytest.fixture(autouse=True)
def _nothing_to_come(monkeypatch):
    """Says the daily scan of the series, as fresh as each question, of every one of them."""
    monkeypatch.setattr(scan, "_cache", {"series": [], "told": TOLD})
    monkeypatch.setattr(scan, "_written_at", None)


def _show(series: str, count: int = 4, story: str = "", **more) -> list[dict]:
    """Its episodes, whose titles and lengths are those of no other."""
    first = 1300 + sum(map(ord, series + story)) % 97 * 13
    return [
        episode(n, series=series, Name=f"Story {story or series} {n}", RunTimeTicks=(first + 7 * n) * TICKS_PER_SECOND, **more)
        for n in range(1, count + 1)
    ]


async def _watches(db, items: list[dict], start: datetime = START - 200 * DAY) -> None:
    """Alice, one an hour, as the collector keeps them."""
    for n, item in enumerate(items):
        at = start + n * HOUR
        db.add(PlaybackSession(
            session_key=f"{item['Id']}-{at:%d%H}", user_id="emby-alice", user_name="alice", item_id=item["Id"], item_name=item["Name"],
            item_type="Episode", series_id=item["SeriesId"], series_name=item["SeriesName"], season_number=item["ParentIndexNumber"],
            episode_number=item["IndexNumber"], duration_ticks=item["RunTimeTicks"], started_at=at, last_seen_at=at + HOUR / 2,
            ended_at=at + HOUR / 2, completed_at=at + HOUR / 2,
        ))
    await db.commit()


async def _index(db, **series: tuple[int, str]) -> None:
    db.add_all(EmbyTmdbIndex(emby_item_id=key, tmdb_id=number, media_type="tv", title=name) for key, (number, name) in series.items())
    await db.commit()


async def _count(db, user_id: int, at: datetime, key: str = WHOLE_SERIES) -> int | None:
    """Half an hour after the reading before ``at``."""
    db.expire_all()
    scan._cache["told_at"] = at.timestamp()
    progress = RULES[key].read(await load_player(db, user_id, [key], now=at - HOUR / 2))
    return progress and progress.value


async def test_a_copy_under_another_name_is_found_by_its_number(db_session, alice):
    """It holds an episode she never saw: nothing else says that both are one series."""
    await _index(db_session, a=(1, "Test Series a"), copy=(1, "Une série"))
    server = MediaServer(series=_show("a"), uhd=[
        {**item, "Id": f"4k-{item['Id']}", "SeriesId": "copy", "SeriesName": "Une série"} for item in _show("a", 5)
    ])
    at = await read(db_session, server)
    await as_known_for_long(db_session)
    await _watches(db_session, _show("a"))
    assert await _count(db_session, alice, at) == 0

    await _watches(db_session, _show("a", 5)[4:], START - 90 * DAY)
    assert await _count(db_session, alice, at) == 1
    assert await _count(db_session, alice, at, WHOLE_SEASONS) == 0  # That one months later.


async def test_a_title_left_out_of_the_statistics_is_not_asked_for(db_session, alice):
    at = await read(db_session, MediaServer(series=_show("a")))
    await as_known_for_long(db_session)
    await _watches(db_session, _show("a", 3))
    assert await _count(db_session, alice, at) == 0

    await set_setting(db_session, "stats.exclusions", '[{"mode": "exact", "value": "Story a 4"}]')
    assert await _count(db_session, alice, at) == 1


async def test_a_library_that_is_not_listed_holds_nobody_back(db_session, alice):
    """Music, or the collections, that show the titles of the others: neither is ever read."""
    at = await read(db_session, MediaServer(series=_show("a")))
    await as_known_for_long(db_session)
    db_session.add_all(
        LibraryCache(lib_id=kind, name=kind, collection_type=kind, complete_readings=0) for kind in ("music", "boxsets")
    )
    await _watches(db_session, _show("a"))
    assert await _count(db_session, alice, at) == 1


@pytest.mark.parametrize("key", [WHOLE_SERIES, WHOLE_SEASONS])
async def test_a_season_with_an_episode_to_come_does_not_count(db_session, alice, key):
    await _index(db_session, a=(1, "Test Series a"))
    at = await read(db_session, MediaServer(series=_show("a")))
    await as_known_for_long(db_session)
    await _watches(db_session, _show("a"))

    def scanned(season: int, air_date: str | None, status: str = "upcoming", series: str = "Returning Series", more=()) -> None:
        scan.set_cache({"told": TOLD, "series": [{"tmdb_id": 1, "status": series, "seasons": [{"season": season, "episodes": [
            {"episode": 5, "air_date": air_date, "status": status}, *more,
        ]}]}]})

    for season, day, counts in (
        (1, at + 40 * DAY, 0), (1, at - 10 * DAY, 0),  # To come, or out and not in the library yet.
        (1, at - 15 * DAY, 1), (2, at + 40 * DAY, 1),  # Never to be there, or of a season it does not hold.
    ):
        scanned(season, f"{day:%Y-%m-%d}")
        assert await _count(db_session, alice, at, key) == counts, day
    # Announced without a date, until the series ends: it never came then.
    for state, counts in (("Returning Series", 0), ("", 0), ("Ended", 1), ("Canceled", 1)):
        for undated in (None, ""):
            scanned(1, undated, "missing", state)
            assert await _count(db_session, alice, at, key) == counts, state
    # The series went on without it: it never came either.
    scanned(1, None, "missing", more=[{"episode": 6, "air_date": f"{at - 60 * DAY:%Y-%m-%d}", "status": "present"}])
    assert await _count(db_session, alice, at, key) == 1
    scanned(1, None, "missing", more=[{"episode": 4, "air_date": f"{at - 60 * DAY:%Y-%m-%d}", "status": "present"}])
    assert await _count(db_session, alice, at, key) == 0
    scanned(1, f"{at + DAY:%Y-%m-%d}", "present")
    assert await _count(db_session, alice, at, key) == 1


async def test_a_series_the_scan_could_not_number_holds_back_no_other(db_session, alice):
    at = await read(db_session, MediaServer(series=_show("a")))
    await as_known_for_long(db_session)
    await _watches(db_session, _show("a"))
    scan.set_cache({"series": [{"tmdb_id": None, "seasons": [{"season": 1, "episodes": [{"episode": 5, "air_date": "2040-01-01", "status": "upcoming"}]}]}]})
    assert await _count(db_session, alice, at) == 1


@pytest.mark.parametrize("key", [WHOLE_SERIES, WHOLE_SEASONS])
async def test_without_a_scan_of_these_days_nobody_knows_what_is_to_come(db_session, alice, key):
    await _index(db_session, a=(1, "Test Series a"))
    at = await read(db_session, MediaServer(series=[*_show("a"), *_show("b")]))
    await as_known_for_long(db_session)
    await _watches(db_session, _show("a"))
    now = at - HOUR / 2

    async def says(**told: float | None) -> int | None:
        scan.set_cache({"series": [], "told": TOLD, **told})
        progress = RULES[key].read(await load_player(db_session, alice, [key], now=now))
        return progress and progress.value

    # It found nothing to come, or nothing answered it: an empty one looks the same.
    assert await says(told_at=(now - 47 * HOUR).timestamp()) == 1
    for told_at in (None, 0, (now - 49 * HOUR).timestamp(), (now + 49 * HOUR).timestamp()):
        assert await says(told_at=told_at) is None, told_at
    assert await says() is None

    scan.set_cache(None)
    assert RULES[key].read(await load_player(db_session, alice, [key], now=now)) is None


@pytest.mark.parametrize("key", [WHOLE_SERIES, WHOLE_SEASONS])
async def test_a_series_tmdb_never_told_about_is_not_one_that_nothing_is_coming_to(db_session, alice, key):
    """It told of others last night."""
    await _index(db_session, a=(1, "Test Series a"), b=(2, "Test Series b"))
    at = await read(db_session, MediaServer(series=[*_show("a"), *_show("b")]))
    await as_known_for_long(db_session)
    await _watches(db_session, [*_show("a"), *_show("b")])
    for told, counts in (([2], 1), ([1, 2], 2), ([], 0)):
        scan.set_cache({"series": [], "told": told})
        assert await _count(db_session, alice, at, key) == counts


async def test_a_series_without_a_number_waits_for_no_scan(db_session, alice):
    """It never says anything of one."""
    at = await read(db_session, MediaServer(series=_show("a")))
    await as_known_for_long(db_session)
    await _watches(db_session, _show("a"))
    scan.set_cache(None)
    assert RULES[WHOLE_SERIES].read(await load_player(db_session, alice, [WHOLE_SERIES], now=at)).value == 1


@pytest.mark.parametrize("ahead", [timedelta(), 60 * DAY], ids=["on time", "ahead for one reading"])
async def test_a_library_the_server_refuses_is_not_judged_whatever_the_clock_said(db_session, alice, ahead):
    """Its second season comes meanwhile: nothing can say so."""
    server = MediaServer(series=_show("a"))
    at = await read(db_session, server, times=2)
    if ahead:
        await read(db_session, server, at + ahead)
    await as_known_for_long(db_session)
    await _watches(db_session, _show("a"))
    server.titles["series"] += _show("a", story="second", ParentIndexNumber=2)
    server.refuses = lambda params: True
    at = await read(db_session, server, at + 24 * HOUR, times=2)

    assert await _count(db_session, alice, at) is None


async def test_a_series_renamed_in_one_library_stays_one(db_session, alice):
    """The index gives the new name to its number two hours later."""
    copy = [{**item, "Id": f"4k-{item['Id']}", "SeriesId": "copy"} for item in _show("a")]
    await _index(db_session, a=(1, "Test Series a"), copy=(1, "Test Series a"), b=(2, "Test Series b"))
    server = MediaServer(series=[*_show("a"), *_show("b")], uhd=copy)
    at = await read(db_session, server)
    await as_known_for_long(db_session)
    await _watches(db_session, [*copy, *_show("b")])
    assert await _count(db_session, alice, at) == 2

    server.titles["uhd"] = [{**item, "SeriesName": "Le Test"} for item in copy]
    at = await read(db_session, server, at)
    assert await _count(db_session, alice, at) <= 2  # Never one more, for a series under two names.
    await db_session.execute(update(EmbyTmdbIndex).where(EmbyTmdbIndex.emby_item_id == "copy").values(title="Le Test"))
    await db_session.commit()
    assert await _count(db_session, alice, at) == 2


async def test_a_series_without_a_number_is_found_under_the_name_it_took(db_session, alice):
    """Her plays keep the former one."""
    server = MediaServer(series=_show("a"))
    at = await read(db_session, server)
    await _watches(db_session, _show("a"))
    server.titles["series"] = [{**item, "SeriesName": "Le Test"} for item in _show("a")]
    at = await read(db_session, server, at)
    await as_known_for_long(db_session)
    assert await _count(db_session, alice, at) == 1


@pytest.mark.parametrize("index", ["still says so", "forgot it"])
async def test_a_series_that_was_taken_for_another_is_not_that_one(db_session, alice, index):
    """« Y » bore the number of « X » until the admin put it right: she has watched X, and nothing of Y."""
    await _index(db_session, x=(1, "Test Series x"), y=(1, "Test Series x"))
    wrong = [{**item, "SeriesName": "Test Series x"} for item in _show("y")]
    server = MediaServer(series=[*_show("x"), *wrong])
    at = await read(db_session, server)
    server.titles["series"] = [*_show("x"), *_show("y", 6)]
    if index == "forgot it":
        await db_session.execute(delete(EmbyTmdbIndex).where(EmbyTmdbIndex.emby_item_id == "y"))
        await db_session.commit()
    at = await read(db_session, server, at)
    await as_known_for_long(db_session)
    await _watches(db_session, _show("x"))

    assert await _count(db_session, alice, at) == 1
    await _watches(db_session, _show("y"))
    assert await _count(db_session, alice, at) == 1  # Two episodes short.


async def test_a_server_installed_again_gives_nobody_what_another_series_was(db_session, alice):
    """It deals the ids anew: those of the series she watched go to one she never did."""
    mine, other, third = (_show(name) for name in "abc")
    server = MediaServer(series=[*mine, *other, *third])
    at = await read(db_session, server)
    await as_known_for_long(db_session)
    await _watches(db_session, mine)
    assert await _count(db_session, alice, at) == 1

    def under_the_ids_of(items: list[dict], others: list[dict]) -> list[dict]:
        return [{**item, "Id": old["Id"], "SeriesId": old["SeriesId"]} for item, old in zip(items, others, strict=True)]

    server.titles["series"] = [*under_the_ids_of(other, mine), *under_the_ids_of(third, other), *under_the_ids_of(mine, third)]
    at = await read(db_session, server, at)
    await as_known_for_long(db_session)
    assert await _count(db_session, alice, at) == 1
    await _watches(db_session, [item for item in server.titles["series"] if item["SeriesName"] == "Test Series b"][:3], START - 90 * DAY)
    assert await _count(db_session, alice, at) == 1


async def test_the_wait_runs_from_the_first_reading_of_a_series(db_session, alice):
    """Its library was refused the day of the update, when the films were listed."""
    server = MediaServer(films=[film(1)], series=_show("a"))
    server.refuses = lambda params: params["ParentId"] == "series"
    await read(db_session, server)
    server.refuses = lambda params: False
    first = START + 3 * DAY
    await read(db_session, server, first)
    await _watches(db_session, _show("a"))

    for since, counts in ((13 * DAY, None), (15 * DAY, 1)):
        at = await read(db_session, server, first + since)
        await db_session.execute(update(LibraryCache).values(complete_readings=168))
        await db_session.commit()
        assert await _count(db_session, alice, at) == counts


async def test_the_progress_shown_stays_while_the_rule_cannot_tell(db_session, alice):
    """The day of the update, everybody would fall back to nought."""
    await seed_achievements(db_session)
    now = datetime.now(UTC)
    await read(db_session, MediaServer(series=_show("a")), now)
    await _watches(db_session, _show("a"), now - 9 * DAY)
    db_session.add(UserAchievement(user_id=alice, achievement_id="completionist_2", progress=3, unlocked=False))
    await db_session.commit()

    async def shown() -> tuple[int, set[str]]:
        given = {unlock["achievement_id"] for unlock in await check_all_achievements(db_session, alice)}
        progress = await db_session.scalar(select(UserAchievement.progress).where(UserAchievement.achievement_id == "completionist_2"))
        return progress, given & {"completionist_1", "season_binge_1"}

    assert await shown() == (3, set())
    await as_known_for_long(db_session)
    assert await db_session.scalar(select(func.count()).select_from(LibraryCache)) == 1
    assert await shown() == (1, {"completionist_1", "season_binge_1"})
    assert await db_session.scalar(select(func.count()).select_from(LibraryTitle)) == 4
