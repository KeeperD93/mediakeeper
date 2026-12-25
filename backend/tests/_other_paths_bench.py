"""A media server that names the media folders otherwise than this container, and what the Duplicates screen asks."""
from __future__ import annotations

from pathlib import Path

from _duplicates_bench import copy
from _media_helpers import files_left
from _subtitle_fakes import _FakeResponse

from services.emby import folders as emby_folders
from services.emby import library as emby_library

IN_4K, IN_HD = "4" * 40, "1" * 10
POSIX = {"films": "/data/movies", "films4k": "/data/movies4k"}
FILM = ("Test Movie (2020)", "Test Movie.mkv")


class Emby:
    """Lists as copies of one title the files it is given, under the folders it has for them.
    ``others``: what else its libraries hold."""

    def __init__(self, monkeypatch, folders: dict[str, str]) -> None:
        self.folders, self.titles, self.asked = dict(folders), [], []
        self.locations = [{"ItemId": library, "Locations": [folder]} for library, folder in folders.items()]
        self.others: dict[str, list[str]] = {}
        for module in (emby_library, emby_folders):
            monkeypatch.setattr(module, "_get_emby_config", self._config)
            monkeypatch.setattr(module, "get_internal_client", lambda: self)

    async def _config(self, _db):
        return "http://emby.test", "token"

    async def get(self, url, params=None, **_):
        self.asked.append(url.rsplit("/", 1)[-1])
        if url.endswith("VirtualFolders"):
            return _FakeResponse(200, self.locations)
        library = (params or {}).get("ParentId")
        return _FakeResponse(200, {"Items": [{"Path": path} for path in self.others.get(library, [])] if library else self.titles})

    def names(self, library: str, *below: str) -> str:
        folder = self.folders[library]
        return ("\\" if "\\" in folder else "/").join([folder, *below])

    def has(self, *sources: tuple[str, int]) -> None:
        number = len(self.titles)
        self.titles.append({
            "Id": str(number), "Name": f"Test Movie {number}", "Type": "Movie", "ProviderIds": {"Tmdb": str(number)},
            "MediaSources": [{"Path": path, "Size": size, "RunTimeTicks": 60 * 10**7} for path, size in sources],
        })


def two_libraries(media: Path, emby: Emby) -> None:
    """Each with films of its own."""
    for library in ("films", "films4k"):
        names = [("Witness", f"Witness {number}.mkv") for number in (1, 2)]
        emby.others[library] = [emby.names(library, *name) for name in names]
        for folder, name in names:
            copy(media, f"{library}/{folder}", name=name)


def two_copies(media: Path, emby: Emby) -> tuple[dict, dict]:
    """The film in 4K and in HD, each in its library, as the screen shows them."""
    two_libraries(media, emby)
    copy(media, "films4k/Test Movie (2020)", IN_4K)
    copy(media, "films/Test Movie (2020)", IN_HD)
    better, other = shown(emby, "films4k", IN_4K), shown(emby, "films", IN_HD)
    emby.has(*((source["path"], source["size_bytes"]) for source in (better, other)))
    return better, other


def left(media: Path) -> dict[str, str]:
    """What is left on the disk, but what the libraries hold besides."""
    return {path: content for path, content in files_left(media).items() if "/Witness/" not in path}


def shown(emby: Emby, library: str, content: str, *below: str) -> dict:
    return {"path": emby.names(library, *(below or FILM)), "size_bytes": len(content), "duration_s": 60}


async def delete(client, target: dict, *kept: dict) -> dict:
    """What the screen does: it reads the list, then asks."""
    assert (await client.get("/api/duplicates")).status_code == 200
    return await ask(client, target, *kept)


async def ask(client, target: dict, *kept: dict) -> dict:
    response = await client.post("/api/duplicates/delete", json={"copies": [{**target, "kept": list(kept)}]})
    assert response.status_code == 200, response.text
    [result] = response.json()["results"]
    return result
