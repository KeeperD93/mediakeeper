"""The Security tab reads how the request reached the application, and nothing else."""
import pytest

pytestmark = pytest.mark.asyncio

TRANSPORT = "/api/security/transport"


async def test_a_request_in_the_clear_is_reported_as_such(authed_client, monkeypatch):
    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    monkeypatch.delenv("TRUSTED_PROXIES", raising=False)

    resp = await authed_client.get(TRANSPORT)

    assert resp.status_code == 200
    assert resp.json() == {
        "scheme": "http",
        "secure_cookies": False,
        "cookie_secure_set": False,
        "trusted_proxies_set": False,
    }


async def test_a_forced_cookie_flag_does_not_hide_a_clear_scheme(authed_client, monkeypatch):
    # COOKIE_SECURE=true marks the cookie Secure even over plain HTTP. The scheme has to
    # keep telling the truth, or the tab would call an exposed instance protected.
    monkeypatch.setenv("COOKIE_SECURE", "true")

    body = (await authed_client.get(TRANSPORT)).json()

    assert body["scheme"] == "http"
    assert body["secure_cookies"] is True
    assert body["cookie_secure_set"] is True


async def test_the_proxy_allowlist_is_reported_as_a_flag_never_as_its_value(
    authed_client, monkeypatch,
):
    monkeypatch.setenv("TRUSTED_PROXIES", "203.0.113.7")

    body = (await authed_client.get(TRANSPORT)).json()

    assert body["trusted_proxies_set"] is True
    assert "203.0.113.7" not in str(body)


async def test_the_state_is_refused_without_an_admin_session(client):
    assert (await client.get(TRANSPORT)).status_code == 401
