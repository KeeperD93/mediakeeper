"""Jellystats import endpoint coverage."""
from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from core.security import create_access_token
from services.stats_import._activity import _parse_date

_LEAK_MARKER = "/secret/path"


@pytest.mark.asyncio
async def test_jellystats_import_rejects_non_json(client, admin_user):
    client.cookies.set("mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}))

    resp = await client.post(
        "/api/stats/import/jellystats",
        files={"file": ("backup.txt", io.BytesIO(b"{}"), "text/plain")},
    )

    assert resp.status_code == 400
    assert resp.json()["detail"] == "import_invalid_format"


@pytest.mark.asyncio
async def test_jellystats_import_reads_valid_json(client, admin_user):
    client.cookies.set("mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}))

    with patch(
        "api.stats._import.import_jellystats_backup",
        new=AsyncMock(return_value={"imported": 1}),
    ):
        resp = await client.post(
            "/api/stats/import/jellystats",
            files={"file": ("backup.JSON", io.BytesIO(b'{"items": []}'), "application/json")},
        )

    assert resp.status_code == 200
    assert resp.json() == {"imported": 1}


@pytest.mark.asyncio
async def test_jellystats_import_stops_when_file_is_too_large(client, admin_user, monkeypatch):
    client.cookies.set("mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}))
    monkeypatch.setattr("api.stats._import._MAX_IMPORT_SIZE", 8)

    resp = await client.post(
        "/api/stats/import/jellystats",
        files={"file": ("backup.json", io.BytesIO(b'{"items": []}'), "application/json")},
    )

    assert resp.status_code == 413
    assert resp.json()["detail"] == "import_file_too_large"


@pytest.mark.asyncio
async def test_jellystats_import_invalid_json_returns_short_code(client, admin_user):
    """Payload that passes the size gate but is not valid JSON must surface `import_invalid_json`."""
    client.cookies.set("mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}))

    resp = await client.post(
        "/api/stats/import/jellystats",
        files={"file": ("backup.json", io.BytesIO(b"not valid json {{{"), "application/json")},
    )

    assert resp.status_code == 400
    assert resp.json()["detail"] == "import_invalid_json"


@pytest.mark.asyncio
async def test_jellystats_import_backup_failure_returns_short_code(client, admin_user):
    """When import_jellystats_backup raises, the route must surface `import_failed`
    with no fragment of the exception message leaking in the response."""
    client.cookies.set("mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}))

    with patch(
        "api.stats._import.import_jellystats_backup",
        new=AsyncMock(side_effect=RuntimeError(f"{_LEAK_MARKER} boom")),
    ):
        resp = await client.post(
            "/api/stats/import/jellystats",
            files={"file": ("backup.json", io.BytesIO(b'{"items": []}'), "application/json")},
        )

    assert resp.status_code == 400
    assert resp.json()["detail"] == "import_failed"
    assert _LEAK_MARKER not in resp.text


@pytest.mark.parametrize(
    ("raw", "offset_hours"),
    [
        ("2026-01-01T10:00:00", 0),
        ("2026-01-01T10:00:00Z", 0),
        ("2026-01-01 10:00:00", 0),
        ("2026-01-01T12:00:00+02:00", 2),
        ("2026-01-01T10:00:00.123456", 0),
    ],
)
def test_parse_date_always_returns_an_aware_datetime(raw, offset_hours):
    """An imported date is never handed back without a zone: one that carries none
    is read as UTC, one that carries an offset keeps it. A naive value would be
    stored and measured against aware ones, hours off on a server that is not UTC."""
    fallback = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

    parsed = _parse_date(raw, fallback)

    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(hours=offset_hours)
    assert parsed.astimezone(UTC).replace(microsecond=0) == datetime(2026, 1, 1, 10, 0, tzinfo=UTC)


def test_parse_date_falls_back_on_an_unreadable_value():
    """An unparsable date yields the caller's fallback, which is already aware."""
    fallback = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

    assert _parse_date("not a date", fallback) is fallback
    assert _parse_date("", fallback) is fallback
