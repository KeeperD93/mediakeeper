"""Libraries that fill hour after hour, and what the automatic download of subtitles then looks for."""
import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

from models.subtitle_profile import SubtitleProfile
from services import subtitle_auto
from tests._library_inventory_helpers import START, MediaServer, read
from tests._subtitle_fakes import _FakeResponse

STREAMS = [{"Type": "Video"}]


class Automatic:
    """``asked``: the titles looked for on OpenSubtitles, in order, and ``languages`` in which. ``finds``: what a
    search answers. ``gives``: what a download answers. ``streams``, ``paths`` and ``sizes``: by title, when it is
    not a video alone, or matters. ``played``: no file is there, nor OpenSubtitles."""

    def __init__(self, db, monkeypatch, server: MediaServer, *, played: bool = True) -> None:
        self.db, self.server, self.at = db, server, START
        self.asked: list[str] = []
        self.languages: list[str] = []
        self.streams: dict[str, list[dict]] = {}
        self.paths: dict[str, str] = {}
        self.sizes: dict[str, int | None] = {}
        self.finds = AsyncMock(return_value={"results": []})
        self.gives = AsyncMock(return_value={"success": True, "remaining": 9})
        self.answers = True
        monkeypatch.setattr(subtitle_auto, "_get_emby_config", AsyncMock(return_value=("http://emby.test", "k")))
        monkeypatch.setattr(subtitle_auto, "is_configured", AsyncMock(return_value=True))
        monkeypatch.setattr(subtitle_auto, "get_internal_client", lambda: self)
        monkeypatch.setattr(subtitle_auto, "_BETWEEN_SEARCHES_S", 0)
        if not played:
            return
        monkeypatch.setattr(subtitle_auto, "search_subtitles", self._search)
        monkeypatch.setattr(subtitle_auto, "download_subtitle", self.gives)
        monkeypatch.setattr(subtitle_auto, "compute_file_hash", lambda path: None)
        monkeypatch.setattr(subtitle_auto, "_resolve_local_path", AsyncMock(side_effect=lambda db, path, **_: path))

    async def wanted(self, *languages: str) -> None:
        self.db.add(SubtitleProfile(name="Test", is_default=True, auto_download=True, languages=json.dumps(languages or ["fre"])))
        await self.db.commit()

    async def _search(self, _db, *, query: str, languages: str, episode: int = 0, **_) -> dict:
        self.languages.append(languages)
        self.asked.append(f"{query} {episode}" if episode else query)
        return await self.finds(query)

    async def get(self, _url, params, **_):
        """The media server, asked about some of its titles."""
        if not self.answers:
            return _FakeResponse(503, {})
        ids = params["Ids"].split(",")
        items = [item for library in self.server.titles.values() for item in library if item["Id"] in ids]
        return _FakeResponse(200, {"Items": [
            {**item, "MediaSources": [{
                "Path": self.paths.get(item["Name"], f"/media/{item['Id']}.mkv"),
                "Size": self.sizes.get(item["Name"]),
                "MediaStreams": self.streams.get(item["Name"], STREAMS),
            }]}
            for item in items
        ]})

    async def post(self, *_args, **_kwargs):
        return _FakeResponse(204, {})

    async def reads(self, times: int = 1, every: timedelta = timedelta(hours=1)) -> None:
        for _ in range(times):
            await read(self.db, self.server, self.at)
            self.at += every

    async def passes(self, at: datetime | None = None) -> list[str]:
        """What one pass looks for."""
        before = len(self.asked)
        with patch.object(subtitle_auto, "datetime") as clock:
            clock.now.return_value = at or self.at
            await subtitle_auto.check_and_download_new(self.db)
        return self.asked[before:]

    async def settled(self, *languages: str) -> None:
        """Libraries read, then known to bring nothing more: the next title is an arrival."""
        await self.wanted(*languages)
        await self.reads(3)
        assert await self.passes() == []
