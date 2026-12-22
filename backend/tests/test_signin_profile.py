"""What a member's sign-in answers is what the portal opens on: the same profile as
/auth/me, and the one the interface's browser tests sign in with."""
import json
from pathlib import Path

import pytest

from tests._portal_profile_helpers import PORTAL_COOKIE, portal_token
from tests._signin_media_server_helpers import (
    ACCEPTED,
    ADMIN_PASSWORD,
    add_member,
    media_server,
    sign_in,
)

FIXTURES = Path(__file__).resolve().parents[2] / "frontend/e2e/_fixtures"


def _fake(who: str) -> dict:
    return json.loads((FIXTURES / f"signed-in-{who}.json").read_text(encoding="utf-8"))


@pytest.fixture
async def answer(client, db_session) -> dict:
    await add_member(db_session, emby_id="emby-id-a")
    with media_server(ACCEPTED):
        response = await sign_in(client)
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_sign_in_gives_the_profile_auth_me_gives(client, answer):
    client.cookies.set(PORTAL_COOKIE, portal_token("member-a"))
    me = (await client.get("/api/portal/auth/me")).json()["profile"]

    profile = answer["profile"]
    assert profile.keys() == me.keys()
    # No language of its own: the instance's, named by the guide's « Default ».
    assert (profile["language"], profile["instance_language"], profile["effective_language"]) == (None, "fr", "fr")


async def test_the_browser_tests_sign_in_with_the_same_answer(answer):
    fake = _fake("member")

    assert fake.keys() == answer.keys()
    assert fake["profile"].keys() == answer["profile"].keys()
    assert fake["ui"].keys() == answer["ui"].keys()


async def test_an_administrator_signs_in_there_with_the_same_answer_too(client, admin_user):
    response = await sign_in(client, "admin", ADMIN_PASSWORD)

    assert response.status_code == 200, response.text
    assert _fake("admin").keys() == response.json().keys()
