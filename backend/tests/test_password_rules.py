"""A new password the server refuses names the rule it breaks, in a code the
interface knows and words in each language."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_FRONTEND = _ROOT / "frontend" / "src"
_CURRENT = "TestPassword123!"

_REFUSED = {
    "password_too_short": "Abc-123-def",
    "password_too_long": "Abcdefghijkl-123" + "x" * 57,
    "password_no_upper": "abcdefghijkl-123",
    "password_no_digit": "Abcdefghijkl-mno",
    "password_no_special": "Abcdefghijkl123",
    "password_few_unique": "Aaaaaaaaaaaa-111",
}


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "password"), _REFUSED.items())
async def test_a_refused_password_names_the_rule_it_breaks(client, admin_user, code, password):
    login = await client.post(
        "/api/auth/login", json={"username": "admin", "password": _CURRENT},
    )
    assert login.status_code == 200

    resp = await client.post("/api/auth/change-password", json={
        "current_password": _CURRENT,
        "new_password": password,
        "confirm_password": password,
    })

    assert resp.status_code == 422
    assert resp.json()["detail"] == [
        {"type": code, "loc": ["body", "new_password"], "msg": code},
    ]


def test_every_rule_is_covered_here_and_known_to_the_interface():
    schema = (_ROOT / "backend" / "api" / "auth" / "_schemas.py").read_text(encoding="utf-8")
    constants = (_FRONTEND / "constants" / "auth.ts").read_text(encoding="utf-8")

    assert sorted(re.findall(r'_broken_rule\("(\w+)"\)', schema)) == sorted(_REFUSED)
    assert sorted(re.findall(r"'(password_\w+)'", constants)) == sorted(_REFUSED)


@pytest.mark.parametrize("locale", ["fr", "en"])
def test_every_rule_has_a_text(locale):
    messages = json.loads((_FRONTEND / "locales" / f"{locale}.json").read_text(encoding="utf-8"))

    assert _REFUSED.keys() <= messages["common"]["apiError"].keys()
