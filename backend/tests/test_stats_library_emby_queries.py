"""The two Emby calls the library resolver makes: the ancestry, and the admin's user id.

Both answer ``None`` on anything that is not a usable payload, so the resolver falls back
instead of raising at collection time. The ancestry is queried as a user when one is
known: that is the view where Emby names a CollectionFolder at all.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from services.stats_collector._cache import _item_lib_cache
from services.stats_collector._resolver import _emby_admin_user_id, _fetch_ancestors
from tests._stats_library_helpers import GET_CLIENT, _fake_client


@pytest.fixture(autouse=True)
def _clear_lib_cache():
    """The resolver's in-memory cache is module-global — isolate every test."""
    _item_lib_cache.clear()
    yield
    _item_lib_cache.clear()


@pytest.mark.asyncio
async def test_fetch_ancestors_returns_list_on_200():
    ancestors = [{"Type": "CollectionFolder", "Name": "Movies"}]
    with patch(GET_CLIENT, return_value=_fake_client(ancestors)):
        out = await _fetch_ancestors("i1", "http://emby", "k")
    assert out == ancestors


@pytest.mark.asyncio
async def test_fetch_ancestors_none_on_non_list_payload():
    res = SimpleNamespace(status_code=200, json=lambda: {"not": "a list"})
    client = SimpleNamespace(get=AsyncMock(return_value=res))
    with patch(GET_CLIENT, return_value=client):
        assert await _fetch_ancestors("i1", "http://emby", "k") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "said"), [(404, []), (500, []), (502, None), (503, None), (504, None)])
async def test_fetch_ancestors_tells_a_title_it_cannot_place_from_a_server_that_is_away(status, said):
    client = SimpleNamespace(get=AsyncMock(return_value=SimpleNamespace(status_code=status, json=dict)))
    with patch(GET_CLIENT, return_value=client):
        assert await _fetch_ancestors("i1", "http://emby", "k") == said


@pytest.mark.asyncio
async def test_fetch_ancestors_none_when_nothing_answers():
    with patch(GET_CLIENT, return_value=SimpleNamespace(get=AsyncMock(side_effect=TimeoutError))):
        assert await _fetch_ancestors("i1", "http://emby", "k") is None


@pytest.mark.asyncio
async def test_fetch_ancestors_none_on_missing_args():
    assert await _fetch_ancestors("", "http://emby", "k") is None


@pytest.mark.asyncio
async def test_fetch_ancestors_adds_user_id_to_query():
    """A user_id queries the ancestry 'as a user' — the CollectionFolder view."""
    client = _fake_client([{"Type": "CollectionFolder", "Name": "Films"}])
    with patch(GET_CLIENT, return_value=client):
        await _fetch_ancestors("i1", "http://emby", "k", user_id="u42")
    assert client.get.await_args.args[0] == "http://emby/Items/i1/Ancestors?UserId=u42"


@pytest.mark.asyncio
async def test_fetch_ancestors_no_user_id_keeps_plain_query():
    client = _fake_client([])
    with patch(GET_CLIENT, return_value=client):
        await _fetch_ancestors("i1", "http://emby", "k")
    assert client.get.await_args.args[0] == "http://emby/Items/i1/Ancestors"


@pytest.mark.asyncio
async def test_fetch_ancestors_empty_user_id_keeps_plain_query():
    client = _fake_client([])
    with patch(GET_CLIENT, return_value=client):
        await _fetch_ancestors("i1", "http://emby", "k", user_id="")
    assert client.get.await_args.args[0] == "http://emby/Items/i1/Ancestors"


@pytest.mark.asyncio
async def test_emby_admin_user_id_prefers_admin():
    users = [
        {"Id": "u1", "Policy": {"IsAdministrator": False}},
        {"Id": "u2", "Policy": {"IsAdministrator": True}},
    ]
    with patch(GET_CLIENT, return_value=_fake_client(users)):
        assert await _emby_admin_user_id("http://emby", "k") == "u2"


@pytest.mark.asyncio
async def test_emby_admin_user_id_falls_back_to_first_user():
    users = [{"Id": "u1", "Policy": {}}, {"Id": "u2", "Policy": {}}]
    with patch(GET_CLIENT, return_value=_fake_client(users)):
        assert await _emby_admin_user_id("http://emby", "k") == "u1"


@pytest.mark.asyncio
async def test_emby_admin_user_id_none_on_empty():
    with patch(GET_CLIENT, return_value=_fake_client([])):
        assert await _emby_admin_user_id("http://emby", "k") is None


@pytest.mark.asyncio
async def test_emby_admin_user_id_none_on_non_200():
    res = SimpleNamespace(status_code=500, json=lambda: [])
    with patch(GET_CLIENT, return_value=SimpleNamespace(get=AsyncMock(return_value=res))):
        assert await _emby_admin_user_id("http://emby", "k") is None


@pytest.mark.asyncio
async def test_emby_admin_user_id_none_on_error():
    client = SimpleNamespace(get=AsyncMock(side_effect=RuntimeError("boom")))
    with patch(GET_CLIENT, return_value=client):
        assert await _emby_admin_user_id("http://emby", "k") is None
