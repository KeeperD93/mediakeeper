"""The plays of a member go to somebody: an id nobody bears would keep them, with no way back."""
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from services.stats_aggregator import users_admin
from tests._portal_profile_helpers import make_portal_user
from tests._session_tokens import session_token

MERGE = "/api/stats/users/emby-old/merge"


@pytest.fixture
async def a_play(client, db_session, admin_user):
    """A play to hand over, and the administrator signed in."""
    client.cookies.set("mk_token", session_token(admin_user.username, "admin"))

    async def played(emby_user_id: str) -> None:
        db_session.add(PlaybackSession(
            session_key=f"play-{emby_user_id}", user_id=emby_user_id, user_name="alice", item_id="movie-1", item_name="Test Movie",
            item_type="Movie", started_at=datetime(2026, 3, 7, tzinfo=UTC), is_active=False,
        ))
        await db_session.commit()

    await played("emby-old")
    return played


async def test_plays_are_handed_to_an_account_made_again_on_emby(client, db_session, a_play, monkeypatch):
    """Offered by the window, which asks Emby too: nobody has watched with it yet, nor signed in here."""
    monkeypatch.setattr(users_admin, "list_emby_users", AsyncMock(return_value=[{"Id": "emby-new", "Name": "alice"}]))
    assert (await client.post(MERGE, json={"target_user_id": "emby-new"})).json() == {"merged": 1}
    assert await _holders(db_session) == {"emby-new"}


async def _holders(db_session) -> set[str]:
    return set(await db_session.scalars(select(PlaybackSession.user_id)))


@pytest.mark.parametrize("nobody", ["emby-erased", "  ", ""])
async def test_plays_are_not_handed_to_nobody(client, db_session, a_play, nobody):
    await a_play("")  # imported, its member unknown
    answer = await client.post(MERGE, json={"target_user_id": nobody})
    assert (answer.status_code, answer.json()["detail"]) == (404, "user_not_found")
    assert await _holders(db_session) == {"emby-old", ""}


@pytest.mark.parametrize("bears", ["an account", "plays", "two accounts"])
async def test_plays_are_handed_to_whoever_bears_the_id(client, db_session, a_play, bears):
    if bears == "plays":
        await a_play("emby-new")
    else:
        for name in ("bob", "carol")[:2 if bears == "two accounts" else 1]:
            await make_portal_user(db_session, username=name, emby_user_id="emby-new")
    answer = await client.post(MERGE, json={"target_user_id": "emby-new"})
    assert answer.json() == {"merged": 1}
    assert await _holders(db_session) == {"emby-new"}
