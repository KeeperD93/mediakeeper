"""What the installation has nothing of is asked of nobody; in doubt, everything stays as it was."""
import json
from datetime import UTC, datetime, timedelta
from itertools import combinations

import pytest
from sqlalchemy import delete, select, update

from constants.achievements import LACKING_KEY, NEEDS_4K, NEEDS_SERIES, NEEDS_TMDB
from constants.libraries import SETTLED_READINGS
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from models.portal.achievement import UserAchievement
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services import tmdb
from services.backup.restore import SETTINGS_KEPT_ON_RESTORE
from services.portal.achievement_defs import ACHIEVEMENT_DEFS, META_TARGET_CATEGORY
from services.portal.achievements import (
    check_all_achievements,
    get_achievements_for_profile,
    seed_achievements,
)
from services.portal.achievements_required import (
    ULTIMATE,
    load_lacking,
    load_required_trophies,
    master_thresholds,
    required_trophies,
)
from services.portal.trophies_lacking import note_what_is_lacking
from services.portal.trophy_rules import RULES, Player, rule_key
from services.settings import get_setting, set_setting
from tests._library_inventory_helpers import (
    HOUR,
    START,
    MediaServer,
    episode,
    film,
    read,
    titles,
)
from tests._portal_profile_helpers import make_portal_user

NOW = datetime.now(UTC)
DAY = timedelta(days=1)
EVERYTHING = {definition["id"] for definition in ACHIEVEMENT_DEFS}
# Written out: a list read from the code would agree with whatever it says.
OF_WHOLE_SERIES = {
    "completionist_1", "completionist_2", "completionist_3", "completionist_4", "season_binge_1", "season_binge_2", "season_binge_3",
}
LEFT_OUT = {
    NEEDS_SERIES: OF_WHOLE_SERIES | {
        "serial_fan_1", "serial_fan_2", "serial_fan_3", "serial_fan_4", "serial_fan_5",
        "absolute_binge_1", "absolute_binge_2", "absolute_binge_3",
    },
    NEEDS_4K: {"secret_4k"},
    NEEDS_TMDB: OF_WHOLE_SERIES | {
        "requester_1", "requester_2", "requester_3", "requester_4", "requester_5", "ambassador_1", "ambassador_2", "ambassador_3",
        "world_palette_1", "world_palette_2", "world_palette_3", "secret_purist", "secret_triple",
    },
}
MIXES = [frozenset(some) for size in range(4) for some in combinations(LEFT_OUT, size)]


@pytest.mark.parametrize("kind", LEFT_OUT)
def test_what_each_leaves_out_is_what_was_decided(kind):
    assert required_trophies(False) - required_trophies(False, frozenset({kind})) == LEFT_OUT[kind]


@pytest.mark.parametrize("alone", [False, True])
@pytest.mark.parametrize("lacking", MIXES, ids=lambda some: "+".join(sorted(some)) or "nothing")
def test_the_hundred_percent_can_be_reached_whatever_is_lacking(alone, lacking):
    """Every trophy earned by doing something brings all the others, the last tiers of Collector included when asked."""
    required = required_trophies(alone, lacking)
    thresholds = {**{d["id"]: d["threshold"] for d in ACHIEVEMENT_DEFS}, **master_thresholds(required)}
    by_holding = {d["id"] for d in ACHIEVEMENT_DEFS if d["condition_type"] in ("achievements_unlocked", "meta", ULTIMATE)}
    held = dict.fromkeys(required - by_holding, NOW)
    while True:
        player = Player(now=NOW, zone=UTC, held=held, required=required)
        more = {
            d["id"] for d in ACHIEVEMENT_DEFS if d["id"] in by_holding - held.keys()
            and RULES[rule_key(d["id"], d["condition_type"])].read(player).met(thresholds[d["id"]])
        }
        if not more:
            break
        held |= dict.fromkeys(more, NOW)
    assert required <= held.keys()


def test_a_tier_of_collector_is_left_out_only_when_too_few_trophies_are_left():
    """Alone, without a series nor TMDB, 150 of them cannot be held."""
    assert "collector_6" in required_trophies(True, frozenset({NEEDS_4K}))
    assert "collector_6" in required_trophies(False, frozenset({NEEDS_SERIES}))
    assert "collector_6" not in required_trophies(True, frozenset({NEEDS_SERIES}))
    assert "collector_5" in required_trophies(True, frozenset(LEFT_OUT))
    assert "collector_6" in required_trophies(True, frozenset({NEEDS_SERIES}), frozenset({"collector_6"}))


def test_one_held_stays_asked_for_and_the_others_of_its_kind_do_not():
    held = frozenset({"serial_fan_1", "secret_4k"})
    asked = required_trophies(False, frozenset({NEEDS_SERIES}), held)
    assert asked - required_trophies(False, frozenset({NEEDS_SERIES})) == {"serial_fan_1"}


@pytest.fixture(autouse=True)
def tmdb_key(monkeypatch):
    """One is set, unless told otherwise."""
    monkeypatch.setattr(tmdb, "_cached_key", "a-test-key")
    monkeypatch.delenv("TMDB_API_KEY", raising=False)


def _in(height: int | None, number: int) -> dict:
    """A film whose picture has so many lines."""
    return film(number, MediaSources=[{"Size": 10, "MediaStreams": [{"Type": "Audio"}, {"Type": "Video", "Height": height}]}])


async def _lacks(db) -> set[str]:
    await note_what_is_lacking(db)
    return set(await load_lacking(db))


async def _settle(db, *, days_ago: float = 30) -> None:
    """As if the libraries had been read every hour for a week, and their titles there for so long."""
    await db.execute(update(LibraryCache).values(complete_readings=SETTLED_READINGS))
    await db.execute(update(LibraryTitle).values(arrived_at=datetime.now(UTC) - days_ago * DAY))
    await db.commit()


async def test_a_title_says_whether_one_of_its_files_is_in_4k(db_session):
    """By the lines of its picture, as the plays do: a title read before the update says nothing yet."""
    two = _in(1080, 3)
    two["MediaSources"] += _in(2160, 3)["MediaSources"]
    unopened = film(5, MediaSources=[{"Size": 10, "MediaStreams": []}])
    server = MediaServer(
        films=[_in(2160, 1), _in(1080, 2), two, film(4), unopened, _in(None, 6), film(7, MediaSources=None)],
        series=[episode(1, MediaSources=_in(2160, 9)["MediaSources"])],
    )
    at = await read(db_session, server)
    assert {title.item_id: title.is_4k for title in await titles(db_session)} == {
        "f1": True, "f2": False, "f3": True, "f4": None, "f5": False, "f6": False, "f7": None, "s1-1-1": True,
    }
    await db_session.execute(update(LibraryTitle).values(is_4k=None))
    await db_session.commit()
    server.titles["films"][0] = _in(1080, 1)  # Its file replaced meanwhile.
    await read(db_session, server, at)
    assert {title.item_id: title.is_4k for title in await titles(db_session, library_id="films")} == {
        "f1": False, "f2": False, "f3": True, "f4": None, "f5": False, "f6": False, "f7": None,
    }


async def test_nothing_is_lacking_until_the_libraries_are_known(db_session):
    """The day of the update, and for a week on a new installation."""
    assert await _lacks(db_session) == set()  # No library at all.
    await read(db_session, MediaServer(films=[_in(1080, 1)], shows=[]))
    await db_session.execute(update(LibraryCache).values(complete_readings=SETTLED_READINGS - 1))
    await db_session.commit()
    assert await _lacks(db_session) == set()

    await _settle(db_session)
    assert await _lacks(db_session) == {NEEDS_SERIES, NEEDS_4K}


async def test_a_library_of_films_holds_no_series(db_session):
    """However little it was read: only its pictures are not known yet."""
    await read(db_session, MediaServer(films=[_in(1080, 1)]))
    assert await _lacks(db_session) == {NEEDS_SERIES}


async def test_what_was_there_the_day_of_the_update_is_never_lacking(db_session):
    """Its titles have just been listed, none for two weeks: nothing changes."""
    await read(db_session, MediaServer(films=[_in(2160, 1)], series=[episode(1)]))
    await _settle(db_session, days_ago=0)
    assert await _lacks(db_session) == set()


async def test_a_title_whose_picture_is_not_told_leaves_a_doubt(db_session):
    """Not read since the update, or on a media server that does not tell the tracks of the files."""
    await read(db_session, MediaServer(films=[_in(1080, 1), film(2)]))
    await _settle(db_session)
    assert await _lacks(db_session) == {NEEDS_SERIES}


async def test_a_title_that_passes_through_changes_nothing(db_session):
    """Added, then removed ten days later: it was never asked for. One that stays two weeks is, until it is gone."""
    await read(db_session, MediaServer(films=[_in(1080, 1)]))
    await _settle(db_session)
    assert await _lacks(db_session) == {NEEDS_SERIES, NEEDS_4K}

    async def with_one_in_4k(days: float) -> set[str]:
        await db_session.execute(delete(LibraryTitle).where(LibraryTitle.item_id == "f2"))
        db_session.add(LibraryTitle(
            library_id="films", item_id="f2", item_type="Movie", name="Test Movie 2", is_4k=True, missed_readings=0,
            arrived_at=datetime.now(UTC) - days * DAY,
        ))
        await db_session.commit()
        return await _lacks(db_session)
    assert await with_one_in_4k(0) == {NEEDS_SERIES, NEEDS_4K}
    assert await with_one_in_4k(13.9) == {NEEDS_SERIES, NEEDS_4K}
    assert await with_one_in_4k(14.1) == {NEEDS_SERIES}
    # Missed by some readings, it may come back.
    await db_session.execute(update(LibraryTitle).values(missed_readings=SETTLED_READINGS - 1))
    await db_session.commit()
    assert await _lacks(db_session) == {NEEDS_SERIES}
    await db_session.execute(delete(LibraryTitle).where(LibraryTitle.item_id == "f2"))
    await db_session.commit()
    assert await _lacks(db_session) == {NEEDS_SERIES, NEEDS_4K}


async def test_a_library_just_made_changes_nothing_until_it_shows_something(db_session):
    await read(db_session, MediaServer(films=[_in(1080, 1)]))
    await _settle(db_session)
    before = await _lacks(db_session)
    db_session.add(LibraryCache(lib_id="new", name="New", collection_type="tvshows", complete_readings=0))
    await db_session.commit()
    assert await _lacks(db_session) == before


async def test_tmdb_is_lacking_without_a_key_and_only_if_it_never_answered(db_session, monkeypatch):
    monkeypatch.setattr(tmdb, "_cached_key", "")
    assert await _lacks(db_session) == {NEEDS_TMDB}
    db_session.add(EmbyTmdbIndex(emby_item_id="f1", tmdb_id=1, media_type="movie", title="Test Movie 1", enriched_at=NOW))
    await db_session.commit()
    assert await _lacks(db_session) == set()  # Its key was taken away: for a while, or for good.
    await db_session.execute(delete(EmbyTmdbIndex))
    await set_setting(db_session, "tmdb.api_key", "a-test-key")
    assert await _lacks(db_session) == set()


async def test_it_is_written_when_it_changes_only(db_session, caplog):
    await read(db_session, MediaServer(films=[_in(1080, 1)]))
    await _settle(db_session)
    with caplog.at_level("INFO", logger="mediakeeper.portal.achievements"):
        await _lacks(db_session)
        await _lacks(db_session)
    assert caplog.text.count("leaves out") == 1
    assert json.loads(await get_setting(db_session, LACKING_KEY)) == [NEEDS_4K, NEEDS_SERIES]


async def test_a_backup_does_not_bring_back_what_other_libraries_lacked():
    """The last trophy is given for good: until the next pass, an older word would ask for too little."""
    assert LACKING_KEY in SETTINGS_KEPT_ON_RESTORE


async def test_a_small_installation_reaches_its_hundred_percent(db_session):
    """Alice holds all but what takes a series or a 4K title. Everything was asked of her until that was certain."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    lacking = frozenset({NEEDS_SERIES, NEEDS_4K})
    missing = LEFT_OUT[NEEDS_SERIES] | LEFT_OUT[NEEDS_4K] | {ULTIMATE, *META_TARGET_CATEGORY}
    db_session.add_all([
        UserAchievement(user_id=alice.id, achievement_id=trophy, progress=1, unlocked=True, unlocked_at=NOW)
        for trophy in (EVERYTHING - missing) | {"serial_fan_1"}
    ])
    await db_session.commit()

    async def given() -> set[str]:
        return {unlock["achievement_id"] for _ in range(3) for unlock in await check_all_achievements(db_session, alice.id)}
    assert ULTIMATE not in await given()

    await read(db_session, MediaServer(films=[_in(1080, 1)]))
    await _settle(db_session)
    assert await _lacks(db_session) == lacking
    assert await given() == {ULTIMATE, "meta_master_watching", "meta_master_special"}

    asked = await load_required_trophies(db_session, alice.id)
    assert "serial_fan_1" in asked  # Held: it still counts.
    payload = await get_achievements_for_profile(db_session, alice.id)
    assert payload["unlocked_count"] == payload["total_count"] == len(asked)
    shown = {item["id"]: item for item in payload["items"]}
    assert not shown["serial_fan_2"]["required"]  # And shown nevertheless.
    assert shown["serial_fan_2"]["threshold"] == 15

    # A series that stays brings them back, and takes nothing away.
    at = START + HOUR
    await read(db_session, MediaServer(films=[_in(1080, 1)], series=[episode(1)]), at)
    await _settle(db_session)
    assert await _lacks(db_session) == {NEEDS_4K}
    payload = await get_achievements_for_profile(db_session, alice.id)
    assert payload["unlocked_count"] < payload["total_count"]
    held = await db_session.scalars(select(UserAchievement.achievement_id).where(UserAchievement.unlocked.is_(True)))
    assert ULTIMATE in set(held)
