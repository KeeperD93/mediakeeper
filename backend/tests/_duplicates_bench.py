"""Files on a disk, a media server that names them, and the Duplicates routes."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from _media_helpers import single_media_root
from _subtitle_fakes import _FakeResponse

from services import duplicates
from services.emby import library as emby_library

LONG_AGO = 1_700_000_000


def media_root(monkeypatch, tmp_path: Path) -> Path:
    """An empty media folder, on a disk that answers at once."""
    monkeypatch.setattr(duplicates, "LATE_NAMES_S", 0)
    return single_media_root(monkeypatch, tmp_path)


def copy(media: Path, folder: str, content: str | None = None, name: str = "Test Movie.mkv") -> Path:
    """A file nobody has written to for a while: a recent one may still be arriving."""
    path = media / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(folder if content is None else content)
    os.utime(path, (LONG_AGO, LONG_AGO))
    return path


def link_folder(link: Path, folder: Path) -> None:
    """A folder link, a junction on Windows where a symlink needs a privilege."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(folder), str(link))
    else:
        link.symlink_to(folder, target_is_directory=True)


def media_server(monkeypatch, *paths, before_answer=None) -> None:
    """A media server that names these paths as one movie, whatever the disk says."""
    media_server_items(monkeypatch, [movie(i, path) for i, path in enumerate(paths)], before_answer)


def movie(item_id, *paths, tmdb: str = "12345", minutes: int = 0, audio: tuple = ()) -> dict:
    """``audio``: the language of each track, in every file."""
    tracks = [{"Type": "Audio", "Language": language} for language in audio]
    return {
        "Id": str(item_id), "Name": "Test Movie", "Type": "Movie", "ProviderIds": {"Tmdb": tmdb},
        "MediaSources": [{"Path": str(path), "RunTimeTicks": minutes * 60 * 10**7, "MediaStreams": tracks} for path in paths],
    }


def media_server_items(monkeypatch, items: list[dict], before_answer=None) -> None:
    class Client:
        async def get(self, *args, **kwargs):
            if before_answer:
                await before_answer()
            return _FakeResponse(200, {"Items": items})

    async def config(_db):
        return "http://emby.test", "token"

    monkeypatch.setattr(emby_library, "_get_emby_config", config)
    monkeypatch.setattr(emby_library, "get_internal_client", lambda: Client())


async def titles(client, query: str = "") -> list[dict]:
    return (await client.get(f"/api/duplicates{query}")).json()


async def listed(client, query: str = "") -> list[list[str]]:
    return [[source["path"] for source in item["sources"]] for item in await titles(client, query)]


def shown(path, **more) -> dict:
    """A copy as the screen sends it, in a language nobody knows."""
    return {"path": str(path), "audio": ["und"], **more}


def leaving(path, *kept, **told) -> dict:
    """A copy as the screen asks for its deletion, ``kept`` being the versions it says will stay."""
    return {**shown(path), "title": "Test Movie", "kept": [shown(other) for other in kept], **told}


async def delete(client, path, *kept, kept_size: int = 0, for_good: bool = True, **told) -> dict:
    """``told``: what the screen warned the user of."""
    body = leaving(path, **{"kept": [shown(other, size_bytes=kept_size) for other in kept], **told})
    response = await client.post("/api/duplicates/delete", json={"copies": [body], "for_good": for_good})
    assert response.status_code == 200, response.text
    [result] = response.json()["results"]
    return result
