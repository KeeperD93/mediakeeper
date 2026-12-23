"""Played on a dev instance by ``test_instance_cookies``: the names of its cookies are settled
as the server starts, so it takes a process of its own."""
import pytest

from tests._session_tokens import session_token
from tests._signin_media_server_helpers import (
    ADMIN_PASSWORD,
    accepted,
    add_member,
    media_server,
    sign_in,
)

pytestmark = pytest.mark.asyncio

# What the same browser holds of the main instance, one port away.
THEIRS = {"mk_token": "admin-of-the-main-one", "rq_token": "member-of-the-main-one", "mk_csrf": "c" * 43}


@pytest.fixture
def browser(client):
    for name, value in THEIRS.items():
        client.cookies.set(name, value)
    client.headers["X-CSRF-Token"] = THEIRS["mk_csrf"]
    return client


def _touched(answer) -> dict[str, bool]:
    """The cookies this answer changes, and whether each still holds something."""
    lines = [line.split(";")[0].partition("=") for line in answer.headers.get_list("set-cookie")]
    return {name: value not in ("", '""') for name, _, value in lines}


async def test_signing_in_and_out_leaves_the_main_instance_alone(browser, admin_user):
    signed_in = await sign_in(browser, "admin", ADMIN_PASSWORD)
    assert signed_in.status_code == 200
    # The proof every form sends is shared, compared with itself: it opens nothing.
    assert _touched(signed_in) == {"mk_token_dev": True, "rq_token_dev": True, "mk_csrf": True}
    for url in ("/api/auth/me", "/api/portal/auth/me"):
        assert (await browser.get(url)).status_code == 200

    signed_out = await browser.post("/api/auth/logout")

    assert signed_out.json()["success"] is True
    assert _touched(signed_out) == {"mk_token_dev": False, "rq_token_dev": False}


async def test_a_member_signs_in_beside_the_main_instance(browser, db_session):
    await add_member(db_session, emby_id="emby-id-a")
    with media_server(accepted()):
        assert _touched(await sign_in(browser, password="any")) == {"rq_token_dev": True, "mk_token_dev": False, "mk_csrf": True}


async def test_the_session_of_the_main_instance_opens_nothing_here(browser, admin_user):
    """Even one this instance would accept, both signing with the same secret."""
    browser.cookies.set("mk_token", session_token("admin", "admin"))
    refused = await browser.get("/api/auth/me")
    assert (refused.status_code, refused.json()["detail"]) == (401, "not_authenticated")


async def test_a_form_still_has_to_prove_where_it_comes_from(browser, admin_user):
    browser.cookies.set("mk_token_dev", session_token("admin", "admin"))
    browser.headers["X-CSRF-Token"] = "another"
    refused = await browser.post("/api/auth/locale", json={"locale": "fr"})
    assert (refused.status_code, refused.json()["detail"]) == (403, "csrf_token_invalid")
