"""Emby, TMDB and OpenSubtitles as a test wants them: what each address gives, or how it fails.
Fictional data only."""
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from core import http_client
from models.settings import Setting
from services.emby import config as emby_config
from services.settings import _emby_urls

EMBY = "http://emby.test"
SILENT = object()
# How a service lets the application down. The last one is a proxy in front of it, or a sign-in page.
FAILURES = {"refuses": 503, "is silent": SILENT, "answers something else": "<html>Sign in</html>"}
each_failure = pytest.mark.parametrize("failure", FAILURES.values(), ids=FAILURES)

_SETTINGS = {
    "emby.enabled": "true", "emby.url": EMBY, "emby.api_key": "k",
    "tmdb.enabled": "true", "tmdb.api_key": "k",
    "opensubtitles.enabled": "true", "opensubtitles.api_key": "k",
}


class Services:
    """``gives``: by path, the JSON it answers, a status and its message, a page of text, the bytes
    of a picture, ``SILENT``, or a function of the request giving one of these. An address nobody filled in is a 404."""

    def __init__(self) -> None:
        self.gives: dict[str, Any] = {"/System/Info": {"ServerName": "Test"}}  # up, whatever it refuses
        self.asked: list[httpx.URL] = []

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url)
        given = self.gives.get(request.url.path, 404)
        if callable(given):
            given = given(request)
        if given is SILENT:
            raise httpx.ReadTimeout("no answer", request=request)
        if isinstance(given, int):  # The media server refuses in plain words, the two others in JSON.
            return httpx.Response(given, text="no") if request.url.host == "emby.test" else httpx.Response(given, json={"message": "no"})
        if isinstance(given, bytes):
            return httpx.Response(200, content=given)
        return httpx.Response(200, text=given) if isinstance(given, str) else httpx.Response(200, json=given)

    def times_asked(self, path: str) -> int:
        return sum(url.path == path for url in self.asked)


def shelf(items: list[dict], *, then: Any = None, after: int | None = None) -> Callable[[httpx.Request], Any]:
    """The ``/Items`` of a media server holding ``items``: it searches, filters and pages as asked.
    From the item number ``after`` on, it answers ``then`` instead."""
    def give(request: httpx.Request) -> Any:
        wanted = request.url.params
        start, limit = int(wanted.get("StartIndex", 0)), int(wanted.get("Limit", len(items)))
        if after is not None and limit and start >= after:
            return then
        found = [
            item for item in items
            if item["Type"] in wanted.get("IncludeItemTypes", item["Type"]).split(",")
            and wanted.get("SearchTerm", "").lower() in item["Name"].lower()
            and wanted.get("ParentId", item.get("ParentId")) == item.get("ParentId")
            and item["Id"] in wanted.get("Ids", item["Id"]).split(",")
        ]
        return {"Items": found[start:start + limit], "TotalRecordCount": len(found)}
    return give


@pytest.fixture
async def services(db_session, monkeypatch):
    """The three of them, set up in the application, answering nothing yet."""
    db_session.add_all(Setting(key=key, value=value) for key, value in _SETTINGS.items())
    await db_session.commit()
    monkeypatch.setattr(emby_config, "_emby_config_cache", None)
    monkeypatch.setattr(_emby_urls, "_emby_server_id_cache", {})
    services = Services()
    async with httpx.AsyncClient(transport=httpx.MockTransport(services.answer)) as client:
        for name in ("_internal_client", "_external_client"):
            monkeypatch.setattr(http_client, name, client)
        yield services
