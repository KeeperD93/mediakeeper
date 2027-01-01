"""What the media server closes to a member is not asked of them for a trophy."""
import json
from datetime import UTC, datetime, timedelta

import pytest

from models.playback_stats import LibraryCache, PlaybackSession
from services.library_access import (
    LIBRARY_ACCESS_SETTING,
    load_library_access,
    read_library_access,
)
from services.portal.gdpr_erased import _identity_keys
from services.portal.trophy_rules import RULES, load_player
from services.settings import get_setting, set_setting
from tests._answering_services import SILENT, services  # noqa: F401 -- fixture
from tests._portal_profile_helpers import make_portal_user

EXPLORER = "library_explorer"
FOLDERS, USERS = "/Library/SelectableMediaFolders", "/Users"
MOVIES, SHOWS, HIDDEN = "lib-1", "lib-2", "lib-3"
NAMES = {MOVIES: "Test Movies", SHOWS: "Test Shows", HIDDEN: "Test Secrets"}
NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)


def _library(library_id: str, folders: int = 1) -> dict:
    return {
        "Id": library_id, "Guid": f"guid-{library_id}", "Name": NAMES[library_id],
        "SubFolders": [{"Id": f"folder-{n}", "Name": "Test"} for n in range(folders)],
    }


def _opens(*library_ids: str, but: tuple[str, ...] = ()) -> dict:
    return {
        "EnableAllFolders": False, "EnabledFolders": [f"guid-{library_id}" for library_id in library_ids],
        "ExcludedSubFolders": [f"guid-{folder}" for folder in but],
    }


def _lets_alice(server, policy: dict | None) -> None:
    server.gives[FOLDERS] = [_library(MOVIES), _library(SHOWS), _library(HIDDEN, folders=2)]
    server.gives[USERS] = [{"Id": "emby-alice", "Name": "Alice", **({} if policy is None else {"Policy": policy})}]


@pytest.mark.parametrize(("policy", "closed"), [
    ({"EnableAllFolders": True, "EnabledFolders": []}, set()),
    (_opens(MOVIES, SHOWS, HIDDEN), set()),
    (_opens(MOVIES, SHOWS), {HIDDEN}),
    (_opens(), {MOVIES, SHOWS, HIDDEN}),
    (_opens(MOVIES, SHOWS, HIDDEN, but=(f"{SHOWS}_folder-0",)), {SHOWS}),
    (_opens(MOVIES, SHOWS, HIDDEN, but=(f"{HIDDEN}_folder-0",)), set()),
], ids=["every library", "each of them", "all but one", "none", "its only folder excluded", "one of its two folders excluded"])
async def test_what_the_settings_of_a_user_close(db_session, services, policy, closed):  # noqa: F811
    _lets_alice(services, policy)
    await read_library_access(db_session)

    access = await load_library_access(db_session)
    assert {library for library, name in NAMES.items() if access.is_closed("emby-alice", library, name)} == closed
    assert {library for library, name in NAMES.items() if access.is_open("emby-alice", library, name)} == NAMES.keys() - closed


@pytest.mark.parametrize("policy", [None, {}, {"EnableAllFolders": False}])
async def test_a_user_nothing_is_said_of_is_neither_let_in_nor_kept_out(db_session, services, policy):  # noqa: F811
    _lets_alice(services, policy)
    await read_library_access(db_session)

    access = await load_library_access(db_session)
    for user in ("emby-alice", "emby-stranger", None):
        assert not access.is_closed(user, MOVIES, NAMES[MOVIES])
        assert not access.is_open(user, MOVIES, NAMES[MOVIES])


@pytest.mark.parametrize("quiet", [FOLDERS, USERS])
@pytest.mark.parametrize("answer", [503, SILENT, "<html>Sign in</html>", []], ids=["refuses", "silent", "a page", "nothing"])
async def test_a_media_server_that_does_not_say_it_changes_nothing(db_session, services, quiet, answer):  # noqa: F811
    _lets_alice(services, _opens(MOVIES, SHOWS))
    await read_library_access(db_session)
    known = await get_setting(db_session, LIBRARY_ACCESS_SETTING)

    services.gives[quiet] = answer
    await read_library_access(db_session)
    assert await get_setting(db_session, LIBRARY_ACCESS_SETTING) == known


async def test_a_library_whose_folders_are_not_told_is_closed_by_its_own_setting_only(db_session, services):  # noqa: F811
    _lets_alice(services, _opens(MOVIES))
    services.gives[FOLDERS] = [_library(MOVIES, folders=0), _library(SHOWS, folders=0)]
    await read_library_access(db_session)

    access = await load_library_access(db_session)
    assert [access.is_closed("emby-alice", library, NAMES[library]) for library in (MOVIES, SHOWS)] == [False, True]


@pytest.mark.parametrize(("hours", "holds"), [(1, True), (23, True), (25, False), (-25, False)])
async def test_what_was_read_long_ago_says_nothing_any_more(db_session, services, hours, holds):  # noqa: F811
    """Switched off for weeks, the trophies are checked before the media server is asked again."""
    _lets_alice(services, _opens(MOVIES, SHOWS))
    await read_library_access(db_session)
    kept = json.loads(await get_setting(db_session, LIBRARY_ACCESS_SETTING))
    # A later version may have kept more, before this one came back.
    kept |= {"read_at": (datetime.now(UTC) - timedelta(hours=hours)).isoformat(), "more": 1}
    await set_setting(db_session, LIBRARY_ACCESS_SETTING, json.dumps(kept))

    access = await load_library_access(db_session)
    assert access.is_closed("emby-alice", HIDDEN, NAMES[HIDDEN]) is access.is_open("emby-alice", MOVIES, NAMES[MOVIES]) is holds


async def test_somebody_erased_at_their_request_is_not_written_down_again(db_session, services):  # noqa: F811
    for key in _identity_keys("emby-alice", None):
        await set_setting(db_session, key, "1")
    _lets_alice(services, _opens(MOVIES))
    await read_library_access(db_session)
    assert "emby-alice" not in await get_setting(db_session, LIBRARY_ACCESS_SETTING)


async def test_without_a_media_server_there_is_nothing_to_read(db_session):
    await read_library_access(db_session)
    assert not await get_setting(db_session, LIBRARY_ACCESS_SETTING)


@pytest.fixture
async def alice(db_session) -> int:
    """She finished a title in every library but the last."""
    user, _ = await make_portal_user(db_session, username="alice")
    db_session.add_all(LibraryCache(lib_id=library, name=name, collection_type="movies") for library, name in NAMES.items())
    db_session.add_all(PlaybackSession(
        session_key=library, user_id="emby-alice", user_name="alice", item_id=f"film-{library}", item_name="Test Movie",
        item_type="Movie", library_id=library, library_name=NAMES[library], started_at=NOON, ended_at=NOON, completed_at=NOON,
    ) for library in (MOVIES, SHOWS))
    await db_session.commit()
    return user.id


async def _has_explorer(db, user_id: int) -> bool:
    return bool(RULES[EXPLORER].read(await load_player(db, user_id, [EXPLORER])).value)


async def test_explorer_only_asks_for_what_the_player_can_open(db_session, services, alice):  # noqa: F811
    assert not await _has_explorer(db_session, alice)  # Nobody knows yet what she can open.

    _lets_alice(services, _opens(MOVIES, SHOWS))
    await read_library_access(db_session)
    assert await _has_explorer(db_session, alice)

    _lets_alice(services, _opens(MOVIES, SHOWS, HIDDEN))
    await read_library_access(db_session)
    assert not await _has_explorer(db_session, alice)


async def test_a_play_in_a_library_closed_since_never_stands_for_an_open_one_of_its_name(db_session, services, alice):  # noqa: F811
    """She finished a title in « Test Shows », closed since, and none in the other one."""
    await db_session.execute(LibraryCache.__table__.update().where(LibraryCache.lib_id == HIDDEN).values(name="test shows"))
    await db_session.commit()
    _lets_alice(services, _opens(MOVIES, HIDDEN))
    await read_library_access(db_session)
    assert not await _has_explorer(db_session, alice)


async def test_explorer_is_not_for_whoever_can_open_nothing(db_session, services, alice):  # noqa: F811
    _lets_alice(services, _opens())
    await read_library_access(db_session)
    assert not await _has_explorer(db_session, alice)


async def test_an_id_given_to_another_library_is_asked_for(db_session, services, alice):  # noqa: F811
    """A media server installed again, until its settings are read: the trophy is given for good."""
    _lets_alice(services, _opens(MOVIES, SHOWS))
    await read_library_access(db_session)
    await db_session.execute(LibraryCache.__table__.update().where(LibraryCache.lib_id == HIDDEN).values(name="Test Cartoons"))
    await db_session.commit()
    assert not await _has_explorer(db_session, alice)
