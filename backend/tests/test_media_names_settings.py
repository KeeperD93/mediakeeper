"""How files are named: saved for every administrator, and refused when it would name them wrongly."""
import asyncio
import json

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from constants.media_names import MOVIE_MODEL, SERIES_MODEL
from services.media_names import NamingSettings, Rule, get_naming, save_naming, why_refused
from services.media_names import _settings as naming
from services.media_names._settings import NAMING_SETTING
from services.settings import get_setting, set_setting
from tests._postgres_database import needs_postgres, somebody_waits

USUAL = {"language": "", "digits": 2, "series": SERIES_MODEL, "movie": MOVIE_MODEL, "rules": [], "saved": []}
RULE = {"find": "HDLight", "replace": "1080p", "is_expression": False, "is_on": True}
SAVED = {"name": "Short", "series": "S{season}E{episode}", "movie": "{title}", "language": "fr-FR"}


@pytest.mark.asyncio
async def test_the_usual_names_until_something_is_saved(authed_client):
    answer = await authed_client.get("/api/media/naming")
    assert (answer.status_code, answer.json()) == (200, USUAL)


@pytest.mark.asyncio
async def test_what_one_administrator_saves_is_read_by_all(authed_client):
    mine = USUAL | {"language": "de-DE", "digits": 3, "series": "{season}x{episode}", "rules": [RULE], "saved": [SAVED]}
    answer = await authed_client.put("/api/media/naming", json={"settings": mine, "replaces": USUAL})
    assert (answer.status_code, answer.json()) == (200, mine)
    assert (await authed_client.get("/api/media/naming")).json() == mine


@pytest.mark.asyncio
async def test_a_page_left_open_does_not_write_over_newer_settings(authed_client, db_session):
    await set_setting(db_session, NAMING_SETTING, json.dumps(USUAL | {"digits": 3}))

    answer = await authed_client.put(
        "/api/media/naming", json={"settings": USUAL | {"language": "fr-FR"}, "replaces": USUAL},
    )

    assert (answer.status_code, answer.json()["detail"]) == (409, "naming_changed")
    assert (await get_naming(db_session)).digits == 3


@needs_postgres
@pytest.mark.asyncio
async def test_of_two_administrators_at_the_same_instant_the_second_is_told(db_session, monkeypatch):
    """The very first time too, when there is nothing saved yet to hold."""
    write, usual, second = naming.set_setting, NamingSettings(), None

    async def slow_write(db, key, value):
        nonlocal second
        if second is None:
            second = asyncio.create_task(save_naming(db_session, NamingSettings(language="de-DE"), usual))
            await somebody_waits(db_session.bind)
        await write(db, key, value)

    monkeypatch.setattr(naming, "set_setting", slow_write)
    async with asyncio.timeout(20), AsyncSession(db_session.bind, expire_on_commit=False) as first:
        assert await save_naming(first, NamingSettings(digits=3), usual) is True
        assert await second is False

        assert await get_naming(first) == NamingSettings(digits=3)


@pytest.mark.parametrize(("change", "code"), [
    ({"language": "xx-XX"}, "naming_language_unknown"),
    ({"series": "{title} - {name}"}, "naming_model_without_episode"),
    ({"series": "{title} [{date}] {name}"}, None),
    ({"movie": "({year})"}, "naming_model_without_title"),
    ({"saved": [SAVED | {"movie": "Film"}]}, "naming_model_without_title"),
    ({"saved": [SAVED | {"language": "xx-XX"}]}, "naming_language_unknown"),
    ({"rules": [RULE | {"find": "(a+)+b", "is_expression": True}]}, "naming_rule_not_safe"),
    # The same text, not as an expression, is only a text.
    ({"rules": [RULE | {"find": "(a+)+b"}]}, None),
])
@pytest.mark.asyncio
async def test_what_would_name_files_wrongly_is_refused(authed_client, db_session, change, code):
    answer = await authed_client.put("/api/media/naming", json={"settings": USUAL | change, "replaces": USUAL})
    assert answer.json().get("detail") == code
    assert answer.status_code == (400 if code else 200)
    assert bool(await get_setting(db_session, NAMING_SETTING)) is (code is None)


@pytest.mark.parametrize("change", [{"digits": 4}, {"series": "x" * 201}, {"rules": [RULE] * 101}, {"other": 1}])
@pytest.mark.asyncio
async def test_what_the_page_cannot_send_is_refused(authed_client, change):
    answer = await authed_client.put("/api/media/naming", json={"settings": USUAL | change, "replaces": USUAL})
    assert answer.status_code == 422


@pytest.mark.parametrize("raw", ["not json", "[]", '{"digits": 9}', '{"from_a_later_version": 1}'])
@pytest.mark.asyncio
async def test_settings_that_cannot_be_read_give_the_usual_names(db_session, raw):
    await set_setting(db_session, NAMING_SETTING, raw)
    assert await get_naming(db_session) == NamingSettings()
    # And can be replaced: the page showed the usual names.
    assert await save_naming(db_session, NamingSettings(digits=3), NamingSettings())


def test_a_rule_turned_off_is_kept_and_not_applied():
    settings = NamingSettings.model_validate(USUAL | {"rules": [RULE, RULE | {"is_on": False, "find": "Other"}]})
    assert settings.rules_on() == [Rule("HDLight", "1080p")]
    assert why_refused(settings) is None


@pytest.mark.parametrize("method", ["get", "put"])
@pytest.mark.asyncio
async def test_only_an_administrator_reads_or_writes_them(client, method):
    assert (await getattr(client, method)("/api/media/naming")).status_code == 401
