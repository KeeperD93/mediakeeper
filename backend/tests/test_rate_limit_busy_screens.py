"""Screens that ask one route many times keep working under the general limit.

Each of these routes carries its own limit, above 120 a minute or counted for each
member, because an ordinary use of its screen passes the general one.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from core.rate_limit import limiter
from core.security import create_access_token
from models.portal.event import MKEvent, MKEventInvitation
from tests._media_helpers import single_media_root
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token


@pytest.mark.asyncio
async def test_twenty_open_pages_behind_one_address_still_reach_the_server(client):
    """Each page polls the health route every 5 s, and shows it lost after 3 refusals."""
    codes = {(await client.get("/api/health")).status_code for _ in range(20 * 12)}
    assert codes == {200}


@pytest.mark.asyncio
async def test_a_season_of_130_episodes_is_renamed_to_the_last(authed_client, monkeypatch, tmp_path):
    """The media manager sends one call for each file."""
    folder = single_media_root(monkeypatch, tmp_path)
    for number in range(1, 131):
        (folder / f"episode {number}.mkv").touch()

    for number in range(1, 131):
        answer = await authed_client.post("/api/media/rename-batch", json={
            "items": [{"old_path": str(folder / f"episode {number}.mkv"), "new_name": f"Test Show S01E{number:03}.mkv"}],
        })
        assert answer.status_code == 200, f"file {number}: {answer.text}"

    assert sorted(file.name for file in folder.iterdir()) == [
        f"Test Show S01E{number:03}.mkv" for number in range(1, 131)
    ]


@pytest.mark.parametrize("route", [
    "api.duplicates.add_history",
    "api.duplicates.delete_copies",
    "api.media._move.move",
    "api.media._move.move_overwrite",
    "api.media._rename.build_movie",
    "api.media._rename.rename_batch",
    "api.media._rename.rename_folder",
    "api.media._tmdb.tmdb_search_movie",
])
def test_routes_called_back_to_back_allow_sixty_a_second(route):
    [limit] = limiter._route_limits[route]
    assert (limit.limit.amount, limit.limit.GRANULARITY.seconds) == (3600, 60)


@pytest.mark.asyncio
async def test_a_family_shares_a_cinema_room_behind_one_address(client, db_session):
    """A page in the room asks for the messages 35 times a minute."""
    viewers = [(await make_portal_user(db_session, username=name))[0] for name in ("alice", "bob", "carol", "dave")]
    room = MKEvent(
        creator_user_id=viewers[0].id, title="Movie night", kind="private",
        tmdb_ids=[1], scheduled_at=datetime.now(timezone.utc),
    )
    db_session.add(room)
    await db_session.flush()
    db_session.add_all(
        MKEventInvitation(event_id=room.id, user_id=viewer.id, status="accepted") for viewer in viewers
    )
    await db_session.commit()

    async def ask(viewer) -> int:
        client.cookies.set(PORTAL_COOKIE, portal_token(viewer.username))
        return (await client.get(f"/api/portal/events/rooms/{room.id}/messages")).status_code

    assert {await ask(viewer) for _ in range(35) for viewer in viewers} == {200}
    # One member alone is still held to 120.
    assert [await ask(viewers[0]) for _ in range(120 - 35 + 1)].index(429) == 120 - 35


@pytest.mark.asyncio
async def test_a_family_chats_with_the_panel_open_behind_one_address(client, db_session):
    """The panel reports each message it shows as read."""
    names = ("alice", "bob", "carol", "dave", "erin")
    for name in names:
        await make_portal_user(db_session, username=name)

    async def read(name: str) -> int:
        client.cookies.set(PORTAL_COOKIE, portal_token(name))
        return (await client.post("/api/portal/chat/mark-read", json={"up_to": 1})).status_code

    assert {await read(name) for _ in range(30) for name in names} == {200}


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path", "cookie"), [
    ("GET", "/api/auth/me", "mk_token"),
    ("POST", "/api/auth/refresh", "mk_token"),
    ("GET", "/api/portal/auth/me", PORTAL_COOKIE),
])
async def test_a_stranger_cannot_use_up_the_session_checks_of_a_neighbour(
    client, db_session, method, path, cookie,
):
    """Refused there, a signed-in visitor is sent to the sign-in page."""
    await make_portal_user(db_session, username="admin", role="admin")
    strangers = [(await client.request(method, path)).status_code for _ in range(121)]
    assert strangers.index(429) == 120

    scope = "portal" if cookie == PORTAL_COOKIE else "admin"
    client.cookies.set(cookie, create_access_token({"sub": "admin", "scope": scope}))
    assert (await client.request(method, path)).status_code == 200
