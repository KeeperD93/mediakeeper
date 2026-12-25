"""Country of the instance: what it is before anybody picks one, who changes it, and what it leaves behind."""
import re
from pathlib import Path

import pytest
from sqlalchemy import select

from constants.countries import COUNTRY_CODES, COUNTRY_SETTING
from models.portal.audit import AdminAuditLog
from services.instance_country import get_instance_country
from services.portal.admin_settings import get_portal_settings, update_portal_settings
from services.settings import get_all_settings, set_setting, set_settings_map
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

_WIZARD = "/api/system/country"
_PORTAL = "/api/portal/admin/settings"
_LIST = Path(__file__).resolve().parents[2] / "frontend/src/constants/countries.ts"


async def _changes(db) -> list[dict]:
    return [row.payload for row in (await db.execute(
        select(AdminAuditLog).where(AdminAuditLog.action == "system.country_changed").order_by(AdminAuditLog.id)
    )).scalars()]


@pytest.fixture
async def portal_admin(client, db_session):
    user, _ = await make_portal_user(db_session, username="alice", role="admin")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    return client


@pytest.mark.parametrize(("language", "in_force", "on_the_screen"), [
    # Nobody ever gave it a language either: French is a guess, and so is France.
    (None, "FR", ""), ("fr", "FR", "FR"), ("en", "", ""),
])
async def test_an_instance_nobody_asked_keeps_france_in_french_alone(db_session, language, in_force, on_the_screen):
    if language:
        await set_setting(db_session, "portal.default_language", language)

    assert await get_instance_country(db_session) == in_force
    assert (await get_portal_settings(db_session))[COUNTRY_SETTING] == on_the_screen


async def test_a_language_picked_later_does_not_write_a_guess_down(db_session):
    await update_portal_settings(db_session, {"portal.default_language": "en"})

    assert await get_instance_country(db_session) == ""


@pytest.mark.parametrize("country", ["DE", "US", "JP"])
async def test_the_country_picked_is_the_one_in_force(db_session, country):
    await update_portal_settings(db_session, {COUNTRY_SETTING: country})

    assert await get_instance_country(db_session) == country
    assert (await get_portal_settings(db_session))[COUNTRY_SETTING] == country


@pytest.mark.parametrize(("before", "after", "country"), [("fr", "en", "FR"), ("en", "fr", "")])
async def test_a_new_language_moves_no_instance(db_session, before, after, country):
    await set_setting(db_session, "portal.default_language", before)

    await update_portal_settings(db_session, {"portal.default_language": after})

    assert await get_instance_country(db_session) == country


async def test_the_settings_of_the_portal_change_it_and_leave_a_trace(portal_admin, db_session):
    assert (await portal_admin.get(_PORTAL)).json()["country"] == ""

    for country in ("DE", "DE", ""):
        answer = await portal_admin.patch(_PORTAL, json={"country": country})
        assert (answer.status_code, answer.json()["country"]) == (200, country), answer.text

    assert await _changes(db_session) == [{"from": "FR", "to": "DE"}, {"from": "DE", "to": None}]


@pytest.mark.parametrize("country", ["XX", "de", "D", "FRA"])
async def test_the_portal_refuses_what_is_no_country(portal_admin, db_session, country):
    assert (await portal_admin.patch(_PORTAL, json={"country": country})).status_code == 422
    assert await get_instance_country(db_session) == "FR"


async def test_a_member_changes_nothing(client, db_session):
    user, _ = await make_portal_user(db_session, username="bob")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))

    assert (await client.patch(_PORTAL, json={"country": "DE"})).status_code == 403
    assert await _changes(db_session) == []


async def test_the_wizard_is_told_of_a_country_only_once_picked(authed_client, db_session):
    # In French, France is in force: the wizard still offers the one of the browser.
    assert (await authed_client.get(_WIZARD)).json() == {"country": None}

    assert (await authed_client.put(_WIZARD, json={"country": "JP"})).json() == {"country": "JP"}

    assert (await authed_client.get(_WIZARD)).json() == {"country": "JP"}
    assert await get_instance_country(db_session) == "JP"
    assert await _changes(db_session) == [{"from": "FR", "to": "JP"}]


@pytest.mark.parametrize("payload", [{"country": "XX"}, {"country": ""}, {"country": "FRA"}, {}, {"country": "FR", "x": 1}])
async def test_the_wizard_saves_a_country_or_nothing(authed_client, payload):
    assert (await authed_client.put(_WIZARD, json=payload)).status_code == 422
    assert (await authed_client.get(_WIZARD)).json() == {"country": None}


@pytest.mark.parametrize("method", ["get", "put"])
async def test_the_wizard_needs_an_admin_session(client, method):
    assert (await client.request(method, _WIZARD, json={"country": "FR"})).status_code == 401


async def test_a_backup_brings_the_country_back(db_session):
    await set_setting(db_session, COUNTRY_SETTING, "DE")
    kept = await get_all_settings(db_session)
    await set_setting(db_session, COUNTRY_SETTING, "FR")

    await set_settings_map(db_session, kept)

    assert await get_instance_country(db_session) == "DE"


def test_the_interface_offers_the_countries_the_server_accepts():
    listed = re.findall(r"\b[A-Z]{2}\b", _LIST.read_text(encoding="utf-8").split("= [")[1])

    assert len(listed) == len(set(listed))
    assert set(listed) == COUNTRY_CODES
