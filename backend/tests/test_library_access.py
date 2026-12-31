"""What the media server closes to a member is not asked of them for a trophy."""
from datetime import UTC, datetime

import pytest

from models.playback_stats import LibraryCache, PlaybackSession
from services.library_access import (
    LIBRARY_ACCESS_SETTING,
    load_library_access,
    read_library_access,
)
from services.portal.trophy_rules import RULES, load_player
from services.settings import get_setting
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


def _lets_alice(services, policy: dict | None) -> None:
    services.gives[FOLDERS] = [_library(MOVIES), _library(SHOWS), _library(HIDDEN, folders=2)]
    services.gives[USERS] = [{"Id": "emby-alice", "Name": "Alice", **({} if policy is None else {"Policy": policy})}]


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
