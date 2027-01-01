"""What a trophy has counted so far, as its player reads it."""
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from models.playback_stats import LibraryCache, PlaybackSession
from models.portal.achievement import Achievement, UserAchievement
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.library_access import LIBRARY_ACCESS_SETTING
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.achievements import seed_achievements
from services.portal.trophy_details import KINDS
from services.portal.trophy_rules import RULES, Title, things_counted
from services.settings import set_setting
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._trophy_rule_helpers import a_play, dropped, player_of

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
DAY = timedelta(days=1)
SECRET_ID = "secret_bilingual"


def _finished(n: int, member: str = "alice", **fields) -> PlaybackSession:
    at = NOON + DAY * n
    return PlaybackSession(**{
        "session_key": f"play-{member}-{n}", "user_id": f"emby-{member}", "user_name": member, "item_id": f"item-{n}",
        "item_name": "Test Movie", "item_type": "Movie", "started_at": at, "ended_at": at, "completed_at": at,
        "is_active": False, "file_name": "Test Movie.mkv", **fields,
    })


async def _alice(client, db, *rows) -> int:
    await seed_achievements(db)
    user, _ = await make_portal_user(db, username="alice")
    db.add_all(rows)
    await db.commit()
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    return user.id


async def _told(db, names: dict[str, str], closed: dict[str, list[str]], ago: timedelta = timedelta(0)) -> None:
    """Who can open which library, as the media server said it ``ago``."""
    kept = {"read_at": (datetime.now(UTC) - ago).isoformat(), "names": names, "closed": closed}
    await set_setting(db, LIBRARY_ACCESS_SETTING, json.dumps(kept))


async def _details(client, trophy: str) -> dict:
    answer = await client.get(f"/api/portal/achievements/{trophy}/details")
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_the_list_is_as_long_as_the_counter():
    """One rule for both: whatever is listed is counted, in the order it came."""
    plays = [
        a_play(NOON, audio_language="fre", subtitle_language="eng", genres="Comedy, Drama"),
        a_play(NOON + DAY, item_id="item-2", audio_language="fra", subtitle_language="und", genres="Comédie, Test Genre"),
        a_play(NOON + 2 * DAY, item_id="item-3", audio_language="jpn", subtitle_language=None),
        dropped(NOON + 3 * DAY, item_id="item-4", audio_language="kor", subtitle_language="kor", genres="Horror"),
    ]
    titles = {
        f"item-{n}": Title(year, language, None, None, removed=False, name="Test Movie")
        for n, year, language in ((1, 1999, "en"), (2, 1991, "xx"), (3, None, "ja"), (4, 2020, "ko"))
    }
    player = player_of(plays, titles=titles)
    listed = {
        "audio_languages": ["fr", "ja"], "subtitle_languages": ["en"], "original_languages": ["en", "ja"],
        "genre_diversity": [35, 18, "test genre"], "decades_watched": [1990],
    }
    assert {key: things_counted(key, player) for key in listed} == listed
    assert {key: RULES[key].read(player).value for key in listed} == {key: len(things) for key, things in listed.items()}


def test_only_the_trophies_that_count_different_things_have_details():
    assert KINDS.keys() <= RULES.keys()
    assert {d["condition_type"] for d in ACHIEVEMENT_DEFS if d["condition_type"] in KINDS} == KINDS.keys()
    assert not [d["id"] for d in ACHIEVEMENT_DEFS if d["condition_type"] in KINDS and d.get("secret")]


@pytest.mark.asyncio
async def test_the_page_knows_which_trophies_to_ask_about(client, db_session):
    await _alice(client, db_session)
    items = (await client.get("/api/portal/achievements/me")).json()["items"]
    families = {item["id"].rsplit("_", 1)[0] for item in items if item["has_details"]}
    assert families == {"globe_trotter", "world_palette", "polyglot", "eclectic", "time_traveler", "explorer"}


@pytest.mark.asyncio
async def test_a_player_reads_their_own_languages_and_how_many_are_left(client, db_session):
    await make_portal_user(db_session, username="bob")
    await _alice(
        client, db_session, _finished(1, audio_language="fre"), _finished(2, audio_language="eng"),
        _finished(3, member="bob", audio_language="kor"),
    )
    asked = await db_session.scalar(select(Achievement.threshold).where(Achievement.id == "globe_trotter_2"))
    assert await _details(client, "globe_trotter_2") == {
        "kind": "languages", "counted": ["fr", "en"], "left": asked - 2, "left_names": [], "since": (NOON + DAY).isoformat(),
    }


@pytest.mark.asyncio
async def test_a_trophy_kept_says_that_today_less_counts(client, db_session):
    """Earned when a language noted without being heard counted too."""
    alice = await _alice(client, db_session, _finished(1, audio_language="fre"))
    db_session.add(UserAchievement(user_id=alice, achievement_id="globe_trotter_1", progress=3, unlocked=True, unlocked_at=NOON))
    await db_session.commit()
    details = await _details(client, "globe_trotter_1")
    assert (details["counted"], details["left"] > 0) == (["fr"], True)


@pytest.mark.asyncio
async def test_the_decade_is_the_one_of_the_index(client, db_session):
    await _alice(client, db_session, _finished(1), EmbyTmdbIndex(
        emby_item_id="item-1", tmdb_id=12345, media_type="movie", title="Test Movie", production_year=1987,
    ))
    details = await _details(client, "time_traveler_1")
    assert (details["kind"], details["counted"]) == ("decades", [1980])


@pytest.mark.asyncio
@pytest.mark.parametrize(("access", "left", "names"), [
    (None, 1, []),
    ({"names": {"lib-2": "Hidden Movies"}, "closed": {"emby-bob": []}}, 1, []),
    ({"names": {"lib-2": "Hidden Movies"}, "closed": {"emby-alice": []}}, 1, ["Hidden Movies"]),
    ({"names": {"lib-2": "Other Movies"}, "closed": {"emby-alice": []}}, 1, []),
    ({"names": {"lib-2": "Hidden Movies"}, "closed": {"emby-alice": ["lib-2"]}}, 0, []),
], ids=["not read yet", "of somebody else", "she can open it", "it had another name", "closed to her"])
async def test_a_library_never_watched_is_named_to_who_can_open_it(client, db_session, access, left, names):
    """The media server may hide it from this player: its name would tell that it exists."""
    if access:
        await _told(db_session, **access)
    await _alice(
        client, db_session, _finished(1, library_id="lib-1", library_name="Test Movies"),
        LibraryCache(lib_id="lib-1", name="Test Movies", collection_type="movies"),
        LibraryCache(lib_id="lib-2", name="Hidden Movies", collection_type="movies"),
        LibraryCache(lib_id="lib-3", name="Test Songs", collection_type="music"),
    )
    details = await _details(client, "explorer_1")
    assert (details["counted"], details["left"], details["left_names"]) == (["Test Movies"], left, names)


@pytest.mark.asyncio
@pytest.mark.parametrize("known", [["lib-2"], ["lib-4"], []], ids=["the first", "the second", "none"])
async def test_one_left_that_may_be_hidden_keeps_the_names_of_them_all(client, db_session, known):
    names = {"lib-2": "Test Shows", "lib-4": "Hidden Movies"}
    await _told(db_session, {one: names[one] for one in known}, {"emby-alice": []})
    await _alice(
        client, db_session, _finished(1, library_id="lib-1", library_name="Test Movies"),
        LibraryCache(lib_id="lib-1", name="Test Movies", collection_type="movies"),
        *(LibraryCache(lib_id=one, name=name, collection_type="movies") for one, name in names.items()),
    )
    details = await _details(client, "explorer_1")
    assert (details["left"], details["left_names"]) == (2, [])


@pytest.mark.asyncio
@pytest.mark.parametrize(("closed", "known_as", "ago", "counted"), [
    ({"emby-alice": ["lib-1"]}, "Test Movies", timedelta(0), []),
    ({"emby-alice": ["lib-1"]}, "Test Movies", 2 * DAY, []),
    ({"emby-alice": []}, "Test Movies", timedelta(0), []),
    ({"emby-alice": [], "emby-bob": ["lib-1"]}, "Hidden Movies", timedelta(0), ["Hidden Movies"]),
    ({"emby-alice": []}, "Hidden Movies", 2 * DAY, ["Hidden Movies"]),
], ids=["closed", "closed, read long ago", "not read since it was renamed", "closed to somebody else", "open, read long ago"])
async def test_a_library_seen_before_is_named_as_her_settings_knew_it(client, db_session, closed, known_as, ago, counted):
    """Closed, then renamed: its new name is not hers to read, however old the settings are."""
    await _told(db_session, {"lib-1": known_as}, closed, ago)
    await _alice(
        client, db_session, _finished(1, library_id="lib-1", library_name="Test Movies"),
        LibraryCache(lib_id="lib-1", name="Hidden Movies", collection_type="movies"),
    )
    assert (await _details(client, "explorer_1"))["counted"] == counted


@pytest.mark.asyncio
async def test_the_plays_count_since_the_first_one_of_anybody(client, db_session):
    await make_portal_user(db_session, username="bob")
    await _alice(client, db_session, _finished(5, audio_language="fre"), _finished(0, member="bob"))
    assert (await _details(client, "globe_trotter_1"))["since"] == NOON.isoformat()


@pytest.mark.asyncio
async def test_an_account_nobody_can_have_played_with_has_nothing_counted(client, db_session):
    await seed_achievements(db_session)
    await make_portal_user(db_session, username="alice", emby_user_id=None)
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    details = await _details(client, "globe_trotter_1")
    assert (details["counted"], details["since"]) == ([], None)


@pytest.mark.asyncio
async def test_a_secret_reads_like_a_trophy_that_does_not_exist(client, db_session):
    """Unlocked or not, and like one that has nothing to list."""
    alice = await _alice(client, db_session)
    db_session.add(UserAchievement(user_id=alice, achievement_id=SECRET_ID, progress=1, unlocked=True, unlocked_at=NOON))
    await db_session.commit()
    answers = [
        await client.get(f"/api/portal/achievements/{trophy}/details")
        for trophy in (SECRET_ID, "secret_butterfly", "movie_buff_1", "no_such_trophy")
    ]
    assert {(answer.status_code, answer.text) for answer in answers} == {(404, answers[0].text)}


@pytest.mark.asyncio
async def test_nobody_reads_them_without_a_session(client, db_session):
    await seed_achievements(db_session)
    assert (await client.get("/api/portal/achievements/globe_trotter_1/details")).status_code == 401


@pytest.mark.asyncio
async def test_opening_them_in_a_loop_is_stopped(client, db_session):
    """Each answer reads every play of the account, whichever trophy it is for."""
    await _alice(client, db_session)
    codes = [
        (await client.get(f"/api/portal/achievements/{trophy}/details")).status_code
        for trophy in ("globe_trotter_1", "eclectic_1", "polyglot_1") * 10 + ("explorer_1",)
    ]
    assert (set(codes[:30]), codes[30]) == ({200}, 429)
