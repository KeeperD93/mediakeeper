"""Closing a user on the media server, then signing their devices out."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.emby import users


@pytest.mark.parametrize("sessions", [
    {"error": "busy"}, "busy", 0, None, [], [{"UserId": "emby-1"}], [{"UserId": "other", "Id": "s2"}],
])
async def test_a_strange_list_of_devices_does_not_cancel_the_closing(db_session, monkeypatch, sessions):
    client = SimpleNamespace(
        post=AsyncMock(return_value=SimpleNamespace(status_code=204, text="")),
        get=AsyncMock(return_value=SimpleNamespace(status_code=200, json=lambda: sessions)),
    )
    monkeypatch.setattr(users, "get_internal_client", lambda: client)
    monkeypatch.setattr(users, "_get_emby_config", AsyncMock(return_value=("http://emby.test", "k")))
    monkeypatch.setattr(users, "get_emby_user", AsyncMock(return_value={"Id": "emby-1", "Policy": {"IsDisabled": False}}))

    assert await users.set_emby_user_enabled(db_session, "emby-1", enabled=False) == {"ok": True}

    assert [call.args[0] for call in client.post.await_args_list] == ["http://emby.test/Users/emby-1/Policy"]
