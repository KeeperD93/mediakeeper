"""Who the check of the image expects to find signed in after an update, without Docker."""
import importlib.util
import json
import tempfile
from http.cookiejar import Cookie
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "scripts" / "check-image.py"


def _cookie(value: str) -> Cookie:
    return Cookie(0, "mk_token", value, None, False, "127.0.0.1", False, False, "/", True, False, None, False, None, None, {})


@pytest.fixture
def script(monkeypatch, tmp_path):
    monkeypatch.setattr(tempfile, "mkdtemp", lambda **_: str(tmp_path))  # It makes its folder when loaded.
    spec = importlib.util.spec_from_file_location("check_image", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "check_running", lambda _: None)
    return module


def _update(script, monkeypatch, *, held: list[str], still_opens: bool) -> int:
    """Update a version holding these tables, once whole and once cut short, to a server its
    cookies open or not. How often its administrator signed in again."""
    signed_in_again = []

    def ask(browser, _method, path, body=None):
        if path == "/api/auth/portal-login":
            signed_in_again.extend([browser] if len(browser.cookies) else [])
            browser.cookies.set_cookie(_cookie("given by the new version"))
            return 200, "{}"
        opens = still_opens or "given by the new version" in {cookie.value for cookie in browser.cookies}
        return (200, '{"opensubtitles": {"password_configured": true}}') if opens else (401, '{"detail": "token_invalid"}')

    monkeypatch.setattr(script.Browser, "ask", ask)
    admin = script.Browser()
    admin.cookies.set_cookie(_cookie("given by the published version"))
    installation = SimpleNamespace(rows=lambda *_, **__: "", sql=lambda _: script.ARTICLE)
    published = script.Published.__new__(script.Published)
    published.admin, published.article = admin, 1
    published.rows = json.dumps({table: {} for table in held})
    for _ in ("whole", "cut short"):
        published.check_updated(installation)
    return len(signed_in_again)


def test_an_update_signs_nobody_out(script, monkeypatch):
    assert _update(script, monkeypatch, held=["users", "closed_sessions"], still_opens=True) == 0
    with pytest.raises(script.CheckFailed, match="answered 401"):
        _update(script, monkeypatch, held=["users", "closed_sessions"], still_opens=False)


def test_from_a_version_whose_sign_ins_could_not_be_closed_everybody_signs_in_once(script, monkeypatch):
    assert _update(script, monkeypatch, held=["users"], still_opens=False) == 2
    with pytest.raises(script.CheckFailed, match="cookies of before"):
        _update(script, monkeypatch, held=["users"], still_opens=True)
