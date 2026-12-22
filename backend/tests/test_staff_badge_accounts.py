"""Staff pseudo and badge on ranking, profile and admin surfaces; how staff
accounts get their pseudo; names a member cannot take.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from constants.staff_badge import STAFF_BADGE_ADMIN
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.portal._pseudo_words import generate_pseudo
from services.portal.admin_users_emby import create_local_user
from services.portal.admin_users_serialize import serialize_admin_user_row
from services.portal.profiles import get_or_create_profile
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

ADMIN_LOGIN = "alice_signin"


@pytest.mark.asyncio
async def test_ranking_shows_a_promoted_admin_pseudo_and_badge(client, db_session):
    # An Emby member promoted to admin still ranks (local accounts never do).
    admin, _ = await make_portal_user(
        db_session, username=ADMIN_LOGIN, display_name="Alice", role="admin",
    )
    member, _ = await make_portal_user(db_session, username="bob_signin", display_name="Bob")
    db_session.add_all([
        XpLedger(user_id=admin.id, action="watch_movie", reference="lb-admin", xp=900),
        XpLedger(user_id=member.id, action="watch_movie", reference="lb-member", xp=400),
    ])
    await db_session.commit()

    client.cookies.set(PORTAL_COOKIE, portal_token(member.username))
    resp = await client.get("/api/portal/achievements/leaderboard/activity")
    assert resp.status_code == 200
    by_user = {it["user_id"]: it for it in resp.json()["items"]}
    assert (by_user[admin.id]["display_name"], by_user[admin.id]["badge"]) == (
        "Alice", STAFF_BADGE_ADMIN,
    )
    assert by_user[member.id]["badge"] is None


@pytest.mark.asyncio
async def test_trophy_ranking_entries_carry_a_badge(client, db_session):
    member, profile = await make_portal_user(db_session, username="bob_signin", display_name="Bob")
    profile.xp = 120
    await db_session.commit()

    client.cookies.set(PORTAL_COOKIE, portal_token(member.username))
    resp = await client.get("/api/portal/achievements/leaderboard?limit=20")
    entry = next(it for it in resp.json()["items"] if it["user_id"] == member.id)
    assert (entry["display_name"], entry["badge"]) == ("Bob", None)


@pytest.mark.asyncio
async def test_admin_profile_preview_shows_pseudo_and_badge(client, db_session):
    admin, _ = await make_portal_user(
        db_session, username=ADMIN_LOGIN, display_name="Alice", role="admin",
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(admin.username))
    resp = await client.get(f"/api/portal/profiles/by-user-id/{admin.id}/public")
    assert resp.status_code == 200
    body = resp.json()
    assert (body["display_name"], body["badge"], body["admin_preview"]) == (
        "Alice", STAFF_BADGE_ADMIN, True,
    )


@pytest.mark.asyncio
async def test_users_page_rows_show_stored_pseudo_and_badge(db_session):
    admin, admin_profile = await make_portal_user(
        db_session, username=ADMIN_LOGIN, display_name="Alice", role="admin",
    )
    member, member_profile = await make_portal_user(
        db_session, username="bob_signin", display_name="Bob",
    )
    admin_row = serialize_admin_user_row(admin_profile, admin)
    member_row = serialize_admin_user_row(member_profile, member)
    assert (admin_row["display_name"], admin_row["badge"]) == ("Alice", STAFF_BADGE_ADMIN)
    assert (member_row["display_name"], member_row["badge"]) == ("Bob", None)


@pytest.mark.asyncio
async def test_admin_created_without_pseudo_never_stores_its_login(db_session, monkeypatch):
    monkeypatch.setenv("MK_ADMIN_USERS", ADMIN_LOGIN)

    async def _no_emby_users(_db):
        return []

    monkeypatch.setattr("services.portal.admin_users_emby.list_emby_users", _no_emby_users)
    body = await create_local_user(
        db_session, username=ADMIN_LOGIN, password="Test-Pass-12345", admin_user_id=None,
    )
    profile = (await db_session.execute(
        select(UserProfile).where(UserProfile.id == body["profile_id"])
    )).scalar_one()
    assert ADMIN_LOGIN not in profile.display_name.casefold()
    assert profile.display_name_must_set is True


@pytest.mark.asyncio
async def test_provisioned_admin_profile_counts_as_unset(db_session, admin_user):
    profile = await get_or_create_profile(db_session, admin_user)
    assert profile.role == "admin"
    assert profile.display_name_must_set is True


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "reason", "status"), [
    ("Administrateur", "reserved", 409),
    ("  administrateur  ", "reserved", 409),
    ("ADMINISTRATOR", "reserved", 409),
    ("Admin istrateur", "reserved", 409),
    # A name holding a zero-width space is turned down before its reading is
    # judged: it hides text, whoever it imitates.
    ("Administrateur\u200b", "invalid", 422),
    ("\uff21\uff44\uff4d\uff49\uff4e", "reserved", 409),  # full-width "Admin"
])
async def test_member_cannot_take_a_staff_name(client, db_session, name, reason, status):
    member, _ = await make_portal_user(
        db_session, username="bob_signin", display_name="Bob", must_set=True,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(member.username))
    check = await client.get("/api/portal/profiles/me/check-username", params={"name": name})
    assert check.json()["reason"] == reason
    put = await client.put("/api/portal/profiles/me", json={"display_name": name})
    assert put.status_code == status
    assert put.json()["detail"] == f"display_name_{reason}"


@pytest.mark.asyncio
async def test_staff_who_owes_a_name_cannot_take_the_pseudo_shown_for_them(client, db_session):
    """The flag counts for staff as for members: while it is set, the generated
    pseudo is what every surface shows, so it is not a name to pick."""
    admin, _ = await make_portal_user(
        db_session, username=ADMIN_LOGIN, display_name=ADMIN_LOGIN,
        role="admin", must_set=True,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(admin.username))
    shown = generate_pseudo(admin.id, "fr")

    check = await client.get(
        "/api/portal/profiles/me/check-username", params={"name": shown},
    )
    assert (check.json()["available"], check.json()["reason"]) == (False, "generated")
    put = await client.put("/api/portal/profiles/me", json={"display_name": shown})
    assert put.status_code == 409
    assert put.json()["detail"] == "display_name_generated"


@pytest.mark.asyncio
@pytest.mark.parametrize("attempt, reason, status", [
    ("Olivia", "taken", 409),
    ("olivia", "taken", 409),
    ("Olıvia", "taken", 409),  # dotless i
    (chr(0x041E) + "livia", "mixed_scripts", 422),  # Cyrillic O
])
async def test_a_member_cannot_take_the_name_a_staff_account_picked(
    client, db_session, attempt, reason, status,
):
    """A staff account holds its name like anyone else: nobody may read the same."""
    await make_portal_user(
        db_session, username=ADMIN_LOGIN, display_name="Olivia",
        role="admin", must_set=False,
    )
    member, _ = await make_portal_user(
        db_session, username="bob_signin", display_name="Bob", must_set=True,
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(member.username))

    check = await client.get(
        "/api/portal/profiles/me/check-username", params={"name": attempt},
    )
    assert (check.json()["available"], check.json()["reason"]) == (False, reason)
    put = await client.put("/api/portal/profiles/me", json={"display_name": attempt})
    assert (put.status_code, put.json()["detail"]) == (status, f"display_name_{reason}")
