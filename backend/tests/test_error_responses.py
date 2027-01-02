"""Server-side failures answer with codes, never English sentences: the
screens translate a ``detail`` code, or name the action that failed."""
from __future__ import annotations

import json
import re

import pytest
from starlette.requests import Request

import main
from core import app_startup


@pytest.mark.asyncio
async def test_requests_during_startup_get_the_starting_code(authed_client, monkeypatch):
    monkeypatch.setattr(app_startup, "_db_ready", False)

    resp = await authed_client.get("/api/backup/info")

    assert resp.status_code == 503
    assert resp.json() == {"detail": "starting"}


@pytest.mark.asyncio
async def test_an_unhandled_error_gives_its_reference_in_the_log_and_no_internals(caplog):
    request = Request({"type": "http", "method": "GET", "path": "/api/x", "headers": [], "query_string": b""})

    resp = await main.global_exception_handler(request, RuntimeError("db password=secret"))

    assert resp.status_code == 500
    answer = json.loads(resp.body)
    reference = answer.pop("reference")
    assert answer == {"error": "internal_error"}
    assert re.fullmatch("[0-9a-f]{8}", reference)
    assert f"Unhandled error {reference} on GET" in caplog.text

    # Drawn for this error alone: the one of another error finds another line.
    other = json.loads((await main.global_exception_handler(request, RuntimeError("again"))).body)
    assert other["reference"] != reference
