from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

import services.emby as emby_service
from services.emby import images
from services.emby.users import list_emby_users
from tests._answering_services import services  # noqa: F401 -- fixture
from tests._profile_media_server import alice  # noqa: F401 -- fixture


def _fake_response(*, status_code=200, payload=None, content=b"", headers=None):
    return SimpleNamespace(
        status_code=status_code,
        json=lambda: payload,
        content=content,
        headers=headers or {},
    )


@pytest.mark.asyncio
async def test_get_raw_sessions_reuses_shared_cache(db_session):
    emby_service.invalidate_emby_config_cache()

    client = SimpleNamespace(
        get=AsyncMock(return_value=_fake_response(
            payload=[{"Id": "sess-1", "UserName": "alice", "NowPlayingItem": {"Id": "movie-1"}}]
        ))
    )

    with patch("services.emby.config.get_active_media_source", new=AsyncMock(return_value={
        "source": "emby",
        "url": "http://emby.test",
        "api_key": "secret",
    })), patch("services.emby.sessions.get_internal_client", return_value=client):
        first = await emby_service.get_raw_sessions(db_session)
        second = await emby_service.get_raw_sessions(db_session)

    assert first == second
    assert client.get.await_count == 1
    emby_service.invalidate_emby_config_cache()


@pytest.mark.asyncio
async def test_proxy_image_reuses_memory_cache(db_session):
    emby_service.invalidate_emby_config_cache()

    client = SimpleNamespace(
        get=AsyncMock(return_value=_fake_response(
            content=b"\xff\xd8\xff poster-bytes",
            headers={"content-type": "image/jpeg"},
        ))
    )

    with patch("services.emby.config.get_active_media_source", new=AsyncMock(return_value={
        "source": "emby",
        "url": "http://emby.test",
        "api_key": "secret",
    })), patch("services.emby.images.get_internal_client", return_value=client):
        first = await emby_service.proxy_image(db_session, "12345")
        second = await emby_service.proxy_image(db_session, "12345")

    assert first == (b"\xff\xd8\xff poster-bytes", "image/jpeg")
    assert second == first
    assert client.get.await_count == 1
    emby_service.invalidate_emby_config_cache()


async def test_a_picture_is_small_unless_a_large_one_is_asked_for(services, alice, monkeypatch):  # noqa: F811
    """One of two heights, never that of whoever asks. Each is kept apart, for the next ones to find theirs."""
    images._reset_image_caches()
    for path in ("/Items/f1/Images/Primary", "/Items/f1/Images/Backdrop", "/Users/u1/Images/Primary"):
        services.gives[path] = lambda request: b"GIF89a %s high" % request.url.params["maxHeight"].encode()

    async def drawn(address: str) -> str:
        answer = await alice.get(f"/api/emby/{address}")
        assert answer.status_code == 200, answer.text
        return answer.text.removeprefix("GIF89a ")

    for _ in range(2):
        assert [await drawn(f"image/f1{more}") for more in ("", "?type=Primary", "?type=Primary&large=true")] == [
            "300 high", "300 high", "900 high",
        ]
        assert [await drawn(f"image/f1?type=Backdrop{more}") for more in ("", "&large=true")] == ["500 high", "500 high"]
        assert [await drawn(f"user-image/u1{more}") for more in ("", "?large=true")] == ["80 high", "400 high"]
    assert services.times_asked("/Items/f1/Images/Primary") == services.times_asked("/Users/u1/Images/Primary") == 2

    for address in ("image/f1", "user-image/u1"):
        assert (await alice.get(f"/api/emby/{address}?large=5000")).status_code == 422
    images._reset_image_caches()


@pytest.mark.parametrize(("payload", "names"), [
    ({"error": "starting"}, []), (["alice"], []), (None, []), ([{"Id": "emby-a", "Name": "alice"}], ["alice"]),
])
@pytest.mark.asyncio
async def test_an_answer_that_lists_no_user_reads_as_none(db_session, payload, names):
    """Emby still starting, or the page of a proxy, behind a 200."""
    client = SimpleNamespace(get=AsyncMock(return_value=_fake_response(payload=payload)))

    with patch("services.emby.users._get_emby_config", new=AsyncMock(return_value=("http://emby.test", "key"))), \
         patch("services.emby.users.get_internal_client", return_value=client):
        users = await list_emby_users(db_session)

    assert [user["Name"] for user in users] == names


@pytest.mark.parametrize(("item", "is_paused", "state"), [
    (None, True, (False, False)),
    (None, False, (False, False)),
    ({"Id": "movie-1", "Name": "Test Movie"}, True, (False, True)),
    ({"Id": "movie-1", "Name": "Test Movie"}, False, (True, False)),
])
@pytest.mark.asyncio
async def test_an_application_left_open_neither_plays_nor_pauses(db_session, item, is_paused, state):
    """Emby can keep the pause of what was last played there, once nothing plays any more."""
    raw = [{"Id": "s1", "UserName": "alice", "NowPlayingItem": item, "PlayState": {"IsPaused": is_paused}}]
    with patch("services.emby.sessions.get_raw_sessions", new=AsyncMock(return_value=raw)):
        [session] = await emby_service.get_sessions(db_session)

    assert (session["is_playing"], session["is_paused"]) == state
