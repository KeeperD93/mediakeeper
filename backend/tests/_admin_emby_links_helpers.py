"""The administrator's links between accounts and Emby users: a media server that lists three
users, the requests, and what they leave behind."""
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from core.security import create_access_token
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription

ACCOUNTS = "/api/portal/admin/users/emby/accounts"
LINKS = "/api/portal/admin/users/emby/links"
LINK_CHANGED = "user.emby_link_changed"
# The fake media server signs in the first; it lists all three.
ALICE = {
    "Id": "emby-id-a", "Name": "alice", "ConnectUserName": "alice@example.com", "Policy": {"IsDisabled": True},
}
BOB = {"Id": "emby-id-b", "Name": "bob"}
CAROL = {"Id": "emby-id-c", "Name": "Carol"}


@pytest.fixture(autouse=True)
def emby_users(monkeypatch) -> list[dict]:
    known = [CAROL, BOB, ALICE]
    for module in ("admin_users_links", "admin_users_emby"):
        monkeypatch.setattr(
            f"services.portal.{module}.list_emby_users", AsyncMock(side_effect=lambda _db: list(known)),
        )
    return known


@pytest.fixture
def admin_client(client, admin_user):
    client.cookies.set("mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}))
    return client


async def profile_of(db, user) -> UserProfile:
    return (await db.execute(
        select(UserProfile).where(UserProfile.user_id == user.id).execution_options(populate_existing=True)
    )).scalar_one()


async def post_links(client, *pairs: tuple[int, str], **agreed) -> dict:
    resp = await client.post(LINKS, json={
        "links": [{"profile_id": profile_id, "emby_user_id": emby_id} for profile_id, emby_id in pairs],
        **agreed,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()


async def trail_of(db, user) -> list[tuple[str, dict | None, int | None]]:
    rows = await db.scalars(
        select(AdminAuditLog).where(AdminAuditLog.target_user_id == user.id).order_by(AdminAuditLog.id)
    )
    return [(row.action, row.payload, row.admin_user_id) for row in rows]


async def add_phone(db, user) -> None:
    db.add(PushSubscription(user_id=user.id, endpoint=f"https://push.test/{user.id}", p256dh="k", auth="a"))
    await db.commit()


async def phones_told(db) -> list[int]:
    return list(await db.scalars(select(PushSubscription.user_id)))
