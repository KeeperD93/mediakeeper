"""The rules of the Duplicates page: kept by the server, the same for every administrator."""
from __future__ import annotations

import pytest

from services.duplicate_rules import RULES_SETTING
from services.settings import set_setting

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
