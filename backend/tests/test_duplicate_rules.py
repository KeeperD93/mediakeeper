"""The rules of the Duplicates page: kept by the server, the same for every administrator."""
from __future__ import annotations

import asyncio

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from services import duplicate_rules
from services.duplicate_rules import RULES_SETTING, get_rules, save_rules
from services.settings import set_setting
from tests._postgres_database import needs_postgres, somebody_waits

URL = "/api/duplicates/rules"
LARGEST = {"field": "keep_largest", "value": ""}
HEVC = {"field": "codec", "value": "HEVC"}


async def _save(client, rules, replaces) -> tuple[int, dict]:
    response = await client.put(URL, json={"rules": rules, "replaces": replaces})
    return response.status_code, response.json()


async def test_the_rules_saved_are_those_read(authed_client):
    assert (await authed_client.get(URL)).json() == {"rules": None}

    assert await _save(authed_client, [HEVC, LARGEST], None) == (200, {"rules": [HEVC, LARGEST]})
    assert (await authed_client.get(URL)).json() == {"rules": [HEVC, LARGEST]}

    # None at all is a choice too: the rules a browser still holds must not come back.
    assert await _save(authed_client, [], [HEVC, LARGEST]) == (200, {"rules": []})
    assert (await authed_client.get(URL)).json() == {"rules": []}


async def test_a_page_left_open_does_not_write_over_newer_rules(authed_client):
    await _save(authed_client, [LARGEST], None)

    for stale in (None, [], [HEVC]):
        assert await _save(authed_client, [HEVC], stale) == (409, {"detail": "rules_changed"})

    assert (await authed_client.get(URL)).json() == {"rules": [LARGEST]}


@needs_postgres
@pytest.mark.parametrize("before", [[LARGEST], None], ids=["rules already there", "the very first ones"])
async def test_of_two_administrators_at_the_same_instant_the_second_is_told(db_session, monkeypatch, before):
    if before:
        assert await save_rules(db_session, before, None)
    write = duplicate_rules.set_setting
    second = None

    async def slow_write(db, key, value):
        nonlocal second
        if second is None:
            second = asyncio.create_task(save_rules(db_session, [HEVC], before))
            await somebody_waits(db_session.bind)
        await write(db, key, value)

    monkeypatch.setattr(duplicate_rules, "set_setting", slow_write)
    async with asyncio.timeout(20), AsyncSession(db_session.bind, expire_on_commit=False) as first:
        assert await save_rules(first, [], before) is True
        assert await second is False

        assert await get_rules(first) == []


async def test_rules_nobody_can_read_apply_nothing_and_can_be_replaced(authed_client, db_session):
    await set_setting(db_session, RULES_SETTING, "[{broken")

    assert (await authed_client.get(URL)).json() == {"rules": []}
    assert await _save(authed_client, [LARGEST], []) == (200, {"rules": [LARGEST]})


@pytest.mark.parametrize("rule", [
    {"field": "keep_newest"}, {"field": "codec", "value": "x" * 33}, {**LARGEST, "keep": "/media/a.mkv"},
])
async def test_an_unknown_rule_is_refused(authed_client, rule):
    assert (await _save(authed_client, [rule], None))[0] == 422


async def test_the_rules_need_a_sign_in(client):
    assert (await client.get(URL)).status_code == 401
    assert (await _save(client, [], None))[0] == 401
