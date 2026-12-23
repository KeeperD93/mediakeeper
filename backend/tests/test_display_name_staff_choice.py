"""An administrator owes a public name like everyone else, and may keep the one stored for
them, their sign-in name: once kept, everybody sees it and nobody else can wear it."""
import pytest
from fastapi import HTTPException
from sqlalchemy import update

from api.auth import ensure_portal_admin_profile
from models.portal.profile import UserProfile
from services.portal._pseudo_words import generate_pseudo
from services.portal.admin_users_actions import update_role
from services.portal.admin_users_security import reset_display_name
from services.portal.profiles import update_profile
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

CHECK_URL = "/api/portal/profiles/me/check-username"
ME_URL = "/api/portal/profiles/me"
WIZARD_URL = "/api/portal/profiles/me/onboarding"


def _sign_in(client, user) -> None:
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))


async def _verdict(client, name: str) -> dict:
    return (await client.get(CHECK_URL, params={"name": name})).json()


async def _seen_name(client, viewer, owner) -> str:
    """The name ``viewer`` reads on a list of ``owner``."""
    _sign_in(client, owner)
    created = await client.post("/api/portal/lists", json={"name": "Essai", "privacy": "public_readonly"})
    assert created.status_code in (200, 201), created.text
    _sign_in(client, viewer)
    return (await client.get(f"/api/portal/lists/{created.json()['id']}")).json()["owner_username"]


@pytest.mark.parametrize("by_wizard", [True, False], ids=["wizard", "name window"])
async def test_a_kept_sign_in_name_is_shown_and_held(client, db_session, by_wizard):
    admin, _ = await make_portal_user(db_session, username="olivia", role="admin", must_set=True)
    member, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    provisional = {generate_pseudo(admin.id, lang) for lang in ("fr", "en")}
    assert await _seen_name(client, member, admin) in provisional
    assert (await _verdict(client, "olivia"))["reason"] == "free"  # Nothing tells it is a sign-in name.

    _sign_in(client, admin)
    if by_wizard:
        choices = {"display_name": "olivia", "language": "en", "is_public": True, "favorite_genres": []}
        kept = await client.post(WIZARD_URL, json=choices)
    else:
        kept = await client.put(ME_URL, json={"display_name": "olivia"})
    assert kept.status_code == 200, kept.text
    assert kept.json()["display_name_must_set"] is False
    assert (await _verdict(client, "olivia"))["reason"] == "current"

    assert await _seen_name(client, member, admin) == "olivia"
    assert (await _verdict(client, "OLIVIA"))["reason"] == "taken"


@pytest.mark.parametrize(("stored", "told"), [
    ("olivia", True), ("Olivia", True), ("0livia", True), ("Chief", False),
])
async def test_the_owner_is_told_when_the_name_to_keep_is_their_sign_in_name(client, db_session, stored, told):
    olivia, _ = await make_portal_user(
        db_session, username="olivia", display_name=stored, role="admin", must_set=True,
    )
    _sign_in(client, olivia)
    profile = (await client.get("/api/portal/auth/me")).json()["profile"]
    assert profile["display_name_is_sign_in_name"] is told


async def test_a_name_another_administrator_holds_cannot_be_kept(client, db_session):
    await make_portal_user(db_session, username="first", display_name="Zo\u00e9", role="admin")
    second, profile = await make_portal_user(
        db_session, username="second", display_name="ZO\u00c9", role="admin", must_set=True,
    )
    _sign_in(client, second)
    body = await _verdict(client, "ZO\u00c9")
    assert (body["available"], body["reason"]) == (False, "taken")
    assert body["suggestions"]
    assert (await client.put(ME_URL, json={"display_name": "ZO\u00c9"})).status_code == 409
    await db_session.refresh(profile)
    assert profile.display_name_must_set is True


async def test_a_sign_in_name_too_short_for_a_pseudo_cannot_be_kept(client, db_session):
    admin, profile = await make_portal_user(db_session, username="jo", role="admin", must_set=True)
    _sign_in(client, admin)
    assert (await _verdict(client, "jo"))["reason"] == "too_short"
    refused = await client.put(ME_URL, json={"display_name": "jo"})
    assert refused.json()["detail"] == "display_name_too_short"
    await db_session.refresh(profile)
    assert profile.display_name_must_set is True


async def test_neither_a_provisional_pseudo_nor_a_reset_name_can_be_kept(client, db_session):
    fresh, _ = await make_portal_user(db_session, username="fresh", role="admin", must_set=True)
    _sign_in(client, fresh)
    assert (await _verdict(client, generate_pseudo(fresh.id, "en")))["reason"] == "generated"

    reset, _ = await make_portal_user(
        db_session, username="reset", display_name="Bob", role="admin", must_set=True, changed_days_ago=10,
    )
    _sign_in(client, reset)
    assert (await _verdict(client, "Bob"))["reason"] == "previous"


async def test_a_member_still_cannot_make_their_sign_in_name_public_by_keeping_it(client, db_session):
    member, _ = await make_portal_user(db_session, username="alice_signin", must_set=True)
    _sign_in(client, member)
    assert (await _verdict(client, "alice_signin"))["available"] is False
    assert (await client.put(ME_URL, json={"display_name": "alice_signin"})).status_code == 409


@pytest.mark.parametrize("role", ["admin", "viewer"])
async def test_a_name_given_at_the_creation_cannot_be_kept_once_reset(client, db_session, admin_user, role):
    """« Create an administrator » with a pseudo stores no date: the reset must not read as
    a name its owner never confirmed, which the portal offers to keep in one click."""
    olivia, profile = await make_portal_user(db_session, username="olivia", display_name="Chief", role=role)
    await reset_display_name(db_session, profile, admin_user_id=admin_user.id)

    _sign_in(client, olivia)
    assert (await client.get(ME_URL)).json()["display_name_changed_at"] is not None  # The window says « reset ».
    assert (await _verdict(client, "Chief"))["reason"] == "previous"
    assert (await client.put(ME_URL, json={"display_name": "Chief"})).status_code == 409


async def test_resetting_a_name_never_confirmed_leaves_the_account_new(client, db_session, admin_user):
    olivia, profile = await make_portal_user(db_session, username="olivia", role="admin", must_set=True)
    await reset_display_name(db_session, profile, admin_user_id=admin_user.id)

    _sign_in(client, olivia)
    assert (await client.get(ME_URL)).json()["display_name_changed_at"] is None
    assert (await _verdict(client, "olivia"))["reason"] == "free"


@pytest.mark.parametrize("by_sign_in", [True, False], ids=["signing in again", "a colleague"])
@pytest.mark.parametrize("name", ["olivia", "Administrateur"])
async def test_back_among_the_staff_the_name_the_role_took_back_may_be_kept_again(
    client, db_session, name, by_sign_in,
):
    olivia, profile = await make_portal_user(
        db_session, username="olivia", display_name=name, role="admin", changed_days_ago=30,
    )
    _sign_in(client, olivia)
    await update_role(db_session, profile, role="viewer", admin_user_id=None)
    assert (await _verdict(client, name))["available"] is False
    assert (await client.put(ME_URL, json={"display_name": name})).status_code in (409, 422)

    await db_session.refresh(profile)
    if by_sign_in:
        await ensure_portal_admin_profile(olivia, db_session)
    else:
        await update_role(db_session, profile, role="admin", admin_user_id=None)
    assert (await _verdict(client, name))["reason"] == "free"
    kept = await client.put(ME_URL, json={"display_name": name})
    assert (kept.status_code, kept.json()["display_name_must_set"]) == (200, False)


async def test_a_reset_name_stays_refused_through_a_change_of_role(client, db_session, admin_user):
    """Turned member then administrator again, by themselves even: no way around the reset."""
    olivia, profile = await make_portal_user(db_session, username="olivia", role="admin", changed_days_ago=30)
    await reset_display_name(db_session, profile, admin_user_id=admin_user.id)
    await update_role(db_session, profile, role="viewer", admin_user_id=olivia.id)
    await ensure_portal_admin_profile(olivia, db_session)

    _sign_in(client, olivia)
    assert (await _verdict(client, "olivia"))["reason"] == "previous"
    assert (await client.put(ME_URL, json={"display_name": "olivia"})).status_code == 409


async def test_a_former_administrator_reads_that_the_name_was_theirs(client, db_session):
    olivia, profile = await make_portal_user(db_session, username="olivia", role="admin", changed_days_ago=30)
    await update_role(db_session, profile, role="viewer", admin_user_id=None)
    _sign_in(client, olivia)
    assert (await _verdict(client, "OLIVIA"))["reason"] == "previous"  # Not « drawn at random ».


async def _change_beside(db_session, profile, **values) -> None:
    """What another request saves once ``profile`` is read, unknown to the object in hand."""
    await db_session.execute(
        update(UserProfile).where(UserProfile.id == profile.id).values(**values)
        .execution_options(synchronize_session=False)
    )
    await db_session.commit()


async def test_a_role_lost_since_the_page_was_read_still_refuses_the_name(db_session):
    _, profile = await make_portal_user(db_session, username="olivia", role="admin", must_set=True)
    await _change_beside(db_session, profile, role="viewer")

    with pytest.raises(HTTPException) as refused:
        await update_profile(db_session, profile, {"display_name": "olivia"})
    assert (refused.value.status_code, refused.value.detail) == (409, "display_name_previous")
    await db_session.refresh(profile)
    assert profile.display_name_must_set is True


async def test_a_name_kept_since_the_page_was_read_is_taken_back_with_the_role(db_session):
    _, profile = await make_portal_user(db_session, username="olivia", role="admin", must_set=True)
    await _change_beside(db_session, profile, display_name_must_set=False)

    await update_role(db_session, profile, role="viewer", admin_user_id=None)
    await db_session.refresh(profile)
    assert profile.display_name_must_set is True
