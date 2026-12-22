"""One display name per member: the comparison columns kept in step with the
name, « taken » on the key and the skeleton, admins and members who still owe a
name holding none, names shaped like a provisional pseudo refused, the race
closed by the unique key, and the provisional pseudo stored at provisioning.

Special characters are written with chr() so the source shows each code point."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from core.security import create_access_token
from models.portal.profile import UserProfile
from models.user import User
from services.portal import admin_users, admin_users_actions
from services.portal import display_name_rules as rules
from services.portal._pseudo_words import generate_pseudo
from services.portal.profiles import get_or_create_profile
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

CHECK_URL = "/api/portal/profiles/me/check-username"
ME_URL = "/api/portal/profiles/me"


async def _login(client, db_session, **kwargs):
    user, profile = await make_portal_user(db_session, **kwargs)
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    return user, profile


async def _verdict(client, name: str) -> str:
    return (await client.get(CHECK_URL, params={"name": name})).json()["reason"]


@pytest.mark.asyncio
async def test_columns_follow_the_name_and_the_flag(db_session):
    _, member = await make_portal_user(db_session, username="bob", display_name=chr(0xC9) + "lodie")
    assert member.display_name_key == chr(0xE9) + "lodie"
    assert member.display_name_skeleton == rules.display_name_skeleton("Elodie")  # accent folded

    # A staff account holds the name it picked, like anyone else.
    _, admin = await make_portal_user(db_session, username="olivia", display_name="OliviaOps", role="admin")
    _, newcomer = await make_portal_user(db_session, username="carol", must_set=True)
    assert admin.display_name_key == "oliviaops"
    assert admin.display_name_skeleton == rules.display_name_skeleton("OliviaOps")
    assert (newcomer.display_name_key, newcomer.display_name_skeleton) == (None, None)

    member.display_name_must_set = True  # reset by an admin
    await db_session.commit()
    assert (member.display_name_key, member.display_name_skeleton) == (None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(("stored", "candidate"), [
    (chr(0xC9) + "lodie", chr(0xE9) + "LODIE"),  # non-ASCII capital
    ("Zo" + chr(0xE9), "Zoe" + chr(0x0301)),  # decomposed form
    ("Copa", chr(0x0421) + chr(0x043E) + chr(0x0440) + chr(0x0430)),  # all Cyrillic, drawn the same
    ("Zoe", "Zo" + chr(0xE9)),  # same skeleton
    ("Nico", "N1co"),
])
async def test_a_name_another_member_shows_is_taken(client, db_session, stored, candidate):
    await make_portal_user(db_session, username="bob", display_name=stored)
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, candidate) == "taken"


MISHA, MILA = "\u041c\u0438\u0448\u0430", "\u041c\u0438\u043b\u0430"
LI_NA = "\u674e\u5a1c"


@pytest.mark.asyncio
@pytest.mark.parametrize(("stored", "candidate"), [
    (MISHA, MILA),
    (MISHA, "\u041b\u044e\u0434\u043c\u0438\u043b\u0430"),  # Lyudmila
    ("\u041f\u0430\u0448\u0430", "\u0414\u0430\u0448\u0430"),  # Pasha, Dasha
    ("\u041a\u0430\u0442\u044f", "Kat"),  # Katya
    ("\u0391\u03bb\u03ad\u03be\u03b7\u03c2", "\u0395\u03bb\u03ad\u03bd\u03b7"),  # Alexis, Eleni
    ("\u0645\u062d\u0645\u062f", "\u062d\u0645\u062f"),  # Mohammed, Hamad
    ("\u05d3\u05e0\u05d9\u05d0\u05dc", "\u05d3\u05e0\u05d4"),  # Daniel, Dana
    ("\u0e21\u0e32\u0e25\u0e35", "\u0e21\u0e32\u0e25\u0e32"),  # Mali, Mala: a vowel sign apart
    ("\u0930\u092e\u093e", "\u0930\u093e\u092e"),  # Rama, Ram
    ("\u304b\u306a\u3048", "\u304c\u306a\u3048"),  # Kanae, Ganae: a voiced mark apart
    (LI_NA + "88", "\u738b\u4f1f88"),  # Li Na, Wang Wei
    ("R\u0416n", "RIn"),
])
async def test_two_names_of_another_alphabet_live_side_by_side(client, db_session, stored, candidate):
    await make_portal_user(db_session, username="bob", display_name=stored)
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, candidate) == "free"


@pytest.mark.asyncio
@pytest.mark.parametrize("copy, reason", [
    (MISHA + "!", "taken"),
    (MISHA.upper(), "taken"),
    (MISHA[:2] + "-" + MISHA[2:], "taken"),
    (MISHA[:3] + chr(0x0301) + MISHA[3:], "taken"),  # an accent
    ("M" + MISHA[1:], "mixed_scripts"),  # a Latin M
])
async def test_a_copy_in_the_same_alphabet_is_still_spotted(client, db_session, copy, reason):
    await make_portal_user(db_session, username="misha", display_name=MISHA)
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, copy) == reason
    assert (await client.put(ME_URL, json={"display_name": copy})).json()["detail"] == f"display_name_{reason}"


@pytest.mark.asyncio
async def test_only_a_name_nobody_holds_is_free(client, db_session):
    await make_portal_user(db_session, username="olivia", display_name="OliviaOps", role="admin")
    await make_portal_user(db_session, username="dave", display_name="DaveLogin", must_set=True)
    await _login(client, db_session, username="carol", display_name="Carol")
    # The staff name is held; the name of an account that still owes one is not.
    assert await _verdict(client, "oliviaops") == "taken"
    assert await _verdict(client, "DaveLogin") == "free"


@pytest.mark.asyncio
@pytest.mark.parametrize("name", [
    "Renard-Bleu-42",
    "renard bleu 7",
    "Golden-Owl-84",
    "Blue" + chr(0x2010) + "Fox" + chr(0x2010) + "99",
])
async def test_a_name_shaped_like_a_provisional_pseudo_is_refused(client, db_session, name):
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, name) == "generated"


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["Renard", "Renard-Bleu", "Hibou-42", "Blue Fox Fan"])
async def test_names_that_only_use_its_words_stay_free(client, db_session, name):
    await _login(client, db_session, username="carol", display_name="Carol")
    assert await _verdict(client, name) == "free"


@pytest.mark.asyncio
async def test_a_member_who_kept_a_provisional_pseudo_must_change_it(client, db_session):
    user, profile = await _login(client, db_session, username="carol", display_name="Carol")
    profile.display_name = generate_pseudo(user.id, "fr")
    await db_session.commit()
    assert await _verdict(client, profile.display_name) == "generated"


@pytest.mark.asyncio
async def test_a_member_who_owes_a_name_is_not_locked(client, db_session):
    # Sent back to « must choose » ten days after a change: free to pick at once.
    await _login(client, db_session, username="carol", display_name="Carol", must_set=True, changed_days_ago=10)
    state = (await client.get("/api/portal/profiles/me/username-state")).json()
    assert (state["must_set"], state["locked"]) == (True, False)
    assert await _verdict(client, "Caroline") == "free"


@pytest.mark.asyncio
async def test_the_same_name_in_decomposed_form_stays_current(client, db_session):
    await _login(client, db_session, username="zoe", display_name="Zo" + chr(0xE9), changed_days_ago=10)
    assert await _verdict(client, "Zoe" + chr(0x0301)) == "current"


@pytest.mark.asyncio
async def test_the_unique_key_refuses_the_second_of_two_saves(client, db_session, monkeypatch):
    await make_portal_user(db_session, username="bob", display_name="Zed")
    await _login(client, db_session, username="carol", display_name="Carol")

    async def nobody(*_args, **_kwargs):  # both saves judged the name free
        return False

    monkeypatch.setattr(rules, "is_display_name_taken", nobody)
    resp = await client.put(ME_URL, json={"display_name": "zed"})
    assert resp.status_code == 409
    assert resp.json()["detail"] == "display_name_taken"
    assert (await client.get(ME_URL)).json()["display_name"] == "Carol"


@pytest.mark.asyncio
async def test_an_admin_rename_to_a_name_in_use_is_refused(db_session):
    await make_portal_user(db_session, username="bob", display_name="Zed")
    user, profile = await make_portal_user(db_session, username="carol", display_name="Carol")
    result = await admin_users.update_user_identity(db_session, profile, user, display_name="ZED")
    assert result == {"error": "display_name_taken"}
    await db_session.refresh(profile)
    assert profile.display_name == "Carol"


@pytest.mark.asyncio
async def test_the_admin_screen_answers_409_for_a_name_in_use(client, admin_user, db_session):
    await make_portal_user(db_session, username="bob", display_name="Zed")
    _, profile = await make_portal_user(db_session, username="carol", display_name="Carol")
    client.cookies.set("mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}))

    resp = await client.patch(f"/api/portal/admin/users/{profile.id}", json={"display_name": "ZED"})

    assert (resp.status_code, resp.json()["detail"]) == (409, "display_name_taken")


@pytest.mark.asyncio
async def test_the_unique_key_refuses_an_admin_rename_judged_free(db_session, monkeypatch):
    await make_portal_user(db_session, username="bob", display_name="Zed")
    user, profile = await make_portal_user(db_session, username="carol", display_name="Carol")

    async def nobody(*_args, **_kwargs):  # a member saved the name after the check
        return False

    monkeypatch.setattr(admin_users, "is_display_name_taken", nobody)
    result = await admin_users.update_user_identity(db_session, profile, user, display_name="zed")
    assert result == {"error": "display_name_taken"}
    await db_session.refresh(profile)
    assert profile.display_name == "Carol"


@pytest.mark.asyncio
@pytest.mark.parametrize(("login", "configured", "role"), [
    ("admin", "olivia", "viewer"),  # a sign-in name equal to « admin » is no admin
    ("olivia", "olivia", "admin"),
])
async def test_a_missing_profile_takes_the_admin_role_from_the_configuration(
    db_session, monkeypatch, login, configured, role,
):
    monkeypatch.setenv("MK_ADMIN_USERS", configured)
    user = User(username=login, hashed_password="x", is_active=True, must_change_password=False)
    db_session.add(user)
    await db_session.commit()

    profile = await get_or_create_profile(db_session, user)
    assert profile.role == role
    # Staff owe a public name like anyone else: the sign-in name is never stored.
    assert profile.display_name_must_set is True
    assert profile.display_name != login


@pytest.mark.asyncio
@pytest.mark.parametrize(("admin_name", "owes_a_name"), [
    ("Administrateur", True),  # reserved for admins
    ("Olivia", True),  # the sign-in name, as stored for an admin
    ("0livia", True),  # reads as the sign-in name
    ("Support", True),  # passes for the team
    ("Captain Nemo", False),
])
async def test_a_former_admin_keeps_only_a_name_a_member_may_wear(db_session, admin_name, owes_a_name):
    await make_portal_user(db_session, username="bob", display_name="Zed")
    # A name a member shows cannot reach a staff profile any more: the unique key
    # refuses it on the way in, which test_an_admin_rename_to_a_name_in_use_is_refused
    # reads from the admin screen.
    _, admin = await make_portal_user(db_session, username="olivia", display_name=admin_name, role="admin")

    result = await admin_users_actions.update_role(db_session, admin, role="viewer", admin_user_id=None)

    assert result == {"ok": True, "role": "viewer"}
    await db_session.refresh(admin)
    assert admin.display_name_must_set is owes_a_name
    assert admin.display_name_key == (None if owes_a_name else "captain nemo")


@pytest.mark.asyncio
async def test_a_missing_profile_is_created_under_its_provisional_pseudo(db_session):
    user = User(username="erin", hashed_password="x", is_active=True, must_change_password=False)
    db_session.add(user)
    await db_session.commit()

    profile = await get_or_create_profile(db_session, user)
    assert profile.display_name == generate_pseudo(user.id, "fr")
    assert profile.display_name_must_set is True
    stored = (await db_session.execute(
        select(UserProfile.display_name).where(UserProfile.user_id == user.id)
    )).scalar_one()
    assert stored != "erin"
