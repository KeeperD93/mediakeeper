"""Duplicates screen: a copy is only deleted while another real one stays on the disk."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest
from _media_helpers import single_media_root
from _subtitle_fakes import _FakeResponse

from services import duplicates
from services.emby import library as emby_library

# The most a test may wait for requests that run side by side: one that never
# comes back must fail the test, not freeze the whole run.
SIDE_BY_SIDE_S = 5


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return single_media_root(monkeypatch, tmp_path)


def _copy(media: Path, folder: str, content: str | None = None) -> Path:
    path = media / folder / "Test Movie.mkv"
    path.parent.mkdir(parents=True)
    path.write_text(folder if content is None else content)
    return path


def _link_folder(link: Path, folder: Path) -> None:
    """A folder link, a junction on Windows where a symlink needs a privilege."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(folder), str(link))
    else:
        link.symlink_to(folder, target_is_directory=True)


def _media_server(monkeypatch, *paths, before_answer=None) -> None:
    """A media server that names these paths as one movie, whatever the disk says."""
    _media_server_items(monkeypatch, [
        {
            "Id": str(i), "Name": "Test Movie", "Type": "Movie", "ProviderIds": {"Tmdb": "12345"},
            "MediaSources": [{"Path": str(path), "Size": 9}],
        }
        for i, path in enumerate(paths)
    ], before_answer)


def _media_server_items(monkeypatch, items: list[dict], before_answer=None) -> None:
    class Client:
        async def get(self, *args, **kwargs):
            if before_answer:
                await before_answer()
            return _FakeResponse(200, {"Items": items})

    async def config(_db):
        return "http://emby.test", "token"

    monkeypatch.setattr(emby_library, "_get_emby_config", config)
    monkeypatch.setattr(emby_library, "get_internal_client", lambda: Client())


async def _listed(client, query: str = "") -> list[list[str]]:
    response = await client.get(f"/api/duplicates{query}")
    return [[source["path"] for source in item["sources"]] for item in response.json()]


async def _delete(client, path, *kept) -> dict:
    response = await client.post(
        "/api/duplicates/delete",
        json={"copies": [{"path": str(path), "kept": [str(other) for other in kept]}]},
    )
    assert response.status_code == 200, response.text
    [result] = response.json()["results"]
    return result


async def test_the_last_copy_is_never_deleted(authed_client, media):
    first, second = _copy(media, "A"), _copy(media, "B")

    assert await _delete(authed_client, second, first) == {"success": True}
    # What a page opened before that deletion still asks for.
    assert await _delete(authed_client, first, second) == {"error": "no_other_copy"}

    assert first.read_text() == "A"
    assert not second.exists()


async def test_two_requests_at_once_leave_one_copy(authed_client, media, monkeypatch):
    first, second = _copy(media, "A"), _copy(media, "B")
    delete_file = duplicates.delete_file

    async def slow_delete(path):
        await asyncio.sleep(0.05)
        return await delete_file(path)

    monkeypatch.setattr(duplicates, "delete_file", slow_delete)

    async with asyncio.timeout(SIDE_BY_SIDE_S):
        results = await asyncio.gather(
            _delete(authed_client, first, second), _delete(authed_client, second, first),
        )

    assert sorted(results, key=str) == [{"error": "no_other_copy"}, {"success": True}]
    assert len(list(media.rglob("*.mkv"))) == 1


async def test_the_version_chosen_to_stay_is_the_one_checked(authed_client, media):
    """Asked to keep a version gone since: the two others stay."""
    gone, second, third = media / "A" / "Test Movie.mkv", _copy(media, "B"), _copy(media, "C")

    response = await authed_client.post("/api/duplicates/delete", json={"copies": [
        {"path": str(second), "kept": [str(gone)]}, {"path": str(third), "kept": [str(gone)]},
    ]})

    assert response.json() == {"results": [{"error": "no_other_copy"}, {"error": "no_other_copy"}]}
    assert second.exists() and third.exists()


@pytest.mark.parametrize("link", ["hard link", "linked folder"])
async def test_two_names_of_one_file_are_not_two_copies(authed_client, media, monkeypatch, link):
    movie = _copy(media, "Films")
    if link == "hard link":
        other = media / "Films" / "Same Movie.mkv"
        os.link(movie, other)
    else:
        _link_folder(media / "Noel", movie.parent)
        other = media / "Noel" / movie.name
    _media_server(monkeypatch, other, movie)

    assert await _listed(authed_client) == []
    assert await _delete(authed_client, other, movie) == {"error": "no_other_copy"}
    assert await _delete(authed_client, movie, other) == {"error": "no_other_copy"}

    assert movie.read_text() == "Films"
    assert other.exists()


async def test_a_link_never_stands_for_its_file_in_the_list(authed_client, media, monkeypatch):
    movie, second = _copy(media, "Films"), _copy(media, "Other")
    _link_folder(media / "Noel", movie.parent)
    _media_server(monkeypatch, media / "Noel" / movie.name, movie, second)

    assert await _listed(authed_client) == [[str(movie), str(second)]]


async def test_a_disc_folder_is_no_other_copy_of_what_it_holds(authed_client, media):
    movie = _copy(media, "Test Movie (2020)")

    assert await _delete(authed_client, movie.parent, movie) == {"error": "no_other_copy"}
    assert await _delete(authed_client, movie, movie.parent) == {"error": "no_other_copy"}

    assert movie.exists()


async def test_a_disc_folder_may_be_the_version_that_stays(authed_client, media):
    movie = _copy(media, "A")
    disc = media / "Disc"
    disc.mkdir()

    assert await _delete(authed_client, movie, disc) == {"error": "no_other_copy"}
    (disc / "VIDEO_TS").mkdir()
    assert await _delete(authed_client, movie, disc) == {"success": True}


async def test_an_empty_file_is_no_copy_but_may_be_deleted(authed_client, media):
    movie, empty = _copy(media, "A"), _copy(media, "B", content="")

    assert await _delete(authed_client, movie, empty) == {"error": "no_other_copy"}
    assert await _delete(authed_client, empty, movie) == {"success": True}

    assert movie.exists() and not empty.exists()


async def test_what_cannot_be_checked_is_never_deleted(authed_client, media, tmp_path, monkeypatch):
    movie, unreadable = _copy(media, "A"), _copy(media, "B")
    elsewhere = tmp_path / "elsewhere.mkv"
    elsewhere.write_text("not in a media folder")
    real_stat = Path.stat

    def stat(self, **kwargs):
        if self.name == movie.name and self.parent.name == "B":
            raise PermissionError("no access")
        return real_stat(self, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", stat)
        # The media server names its files by its own paths, unknown here.
        assert await _delete(authed_client, movie, "/server/films/Test Movie.mkv") == {"error": "copy_not_verified"}
        assert await _delete(authed_client, movie, elsewhere) == {"error": "copy_not_verified"}
        assert await _delete(authed_client, movie, unreadable) == {"error": "copy_not_verified"}
        assert await _delete(authed_client, unreadable, movie) == {"error": "copy_not_verified"}
        assert await _delete(authed_client, elsewhere, movie) == {"error": "path_not_allowed"}
        assert await _delete(authed_client, media / "gone.mkv", movie) == {"error": "not_found"}

    assert movie.exists() and unreadable.exists() and elsewhere.exists()


async def test_a_deletion_empties_the_list_kept_in_memory(authed_client, media, monkeypatch):
    first, second, third = (_copy(media, folder) for folder in "ABC")
    # It has not noticed the deletion yet: it still names the three files.
    _media_server(monkeypatch, first, second, third)
    assert await _listed(authed_client) == [[str(first), str(second), str(third)]]

    await _delete(authed_client, third, first, second)
    assert await _listed(authed_client) == [[str(first), str(second)]]
    assert (await authed_client.get("/api/duplicates/count")).json()["count"] == 1

    await _delete(authed_client, second, first)
    assert await _listed(authed_client) == []
    assert (await authed_client.get("/api/duplicates/count")).json()["count"] == 0


async def test_a_list_asked_before_a_deletion_is_not_kept_after_it(authed_client, media, monkeypatch):
    first, second = _copy(media, "A"), _copy(media, "B")
    asked, answer = asyncio.Event(), asyncio.Event()

    async def before_answer():
        asked.set()
        await answer.wait()

    _media_server(monkeypatch, first, second, before_answer=before_answer)
    real_copies = duplicates._with_real_copies
    monkeypatch.setattr(duplicates, "_with_real_copies", lambda items: items)  # read before the deletion
    async with asyncio.timeout(SIDE_BY_SIDE_S):
        slow_list = asyncio.create_task(_listed(authed_client))
        await asked.wait()
        await _delete(authed_client, second, first)
        answer.set()
        await slow_list
    monkeypatch.setattr(duplicates, "_with_real_copies", real_copies)

    assert await _listed(authed_client) == []


async def test_a_double_episode_is_no_copy_of_its_first_one(authed_client, media, monkeypatch):
    """Deleting the file of episodes 1 and 2 because episode 1 exists alone loses episode 2."""
    single, double, double_again, single_again = (_copy(media, folder) for folder in "ABCD")

    def episode(path, last=None):
        return {
            "Id": path.parent.name, "Name": "Pilot", "SeriesName": "Test Show", "Type": "Episode",
            "ParentIndexNumber": 1, "IndexNumber": 1, "IndexNumberEnd": last,
            "ProviderIds": {"Tmdb": "12345"}, "MediaSources": [{"Path": str(path), "Size": 9}],
        }

    _media_server_items(monkeypatch, [episode(single), episode(double, 2)])
    assert await _listed(authed_client) == []

    # Real copies are still found, one-episode files included when they say so.
    _media_server_items(monkeypatch, [
        episode(single, 1), episode(double, 2), episode(double_again, 2), episode(single_again),
    ])
    assert await _listed(authed_client, "?force=true") == [
        [str(single), str(single_again)], [str(double), str(double_again)],
    ]


async def test_an_ignored_title_stays_ignored_when_a_copy_is_out_of_sight(authed_client, media, monkeypatch):
    paths = [_copy(media, folder) for folder in "ABC"]
    _media_server(monkeypatch, *paths)
    [title] = (await authed_client.get("/api/duplicates")).json()
    await authed_client.post("/api/duplicates/ignored/add", json={"keys": [f"{title['id']}_{title['copies']}"]})

    paths[2].unlink()
    [title] = (await authed_client.get("/api/duplicates?force=true")).json()
    assert (len(title["sources"]), title["copies"]) == (2, 3)
    assert (await authed_client.get("/api/duplicates/count")).json()["count"] == 0

    # A copy the media server had not named before brings the title back.
    _media_server(monkeypatch, *paths, _copy(media, "D"))
    await authed_client.get("/api/duplicates?force=true")
    assert (await authed_client.get("/api/duplicates/count")).json()["count"] == 1


async def test_paths_unknown_here_stay_listed(authed_client, media, monkeypatch):
    """Nothing the media server names is on this disk: that says nothing of the files."""
    named = ["/server/films/a.mkv", str(media / "never mounted" / "b.mkv")]
    _media_server(monkeypatch, *named)

    assert await _listed(authed_client) == [named]


async def test_the_list_is_kept_until_asked_again(authed_client, media, monkeypatch):
    first, second = _copy(media, "A"), _copy(media, "B")
    _media_server(monkeypatch, first, second)
    listed = [[str(first), str(second)]]
    assert await _listed(authed_client) == listed

    _media_server(monkeypatch)

    assert await _listed(authed_client) == listed
    assert await _listed(authed_client, "?force=true") == []


async def test_the_request_names_what_stays(authed_client, media):
    movie = _copy(media, "A")
    for copies in ([], [{"path": str(movie)}], [{"path": str(movie), "kept": []}]):
        response = await authed_client.post("/api/duplicates/delete", json={"copies": copies})
        assert response.status_code == 422
    assert movie.exists()


async def test_deleting_a_copy_needs_a_sign_in(client, media):
    first, second = _copy(media, "A"), _copy(media, "B")

    response = await client.post(
        "/api/duplicates/delete", json={"copies": [{"path": str(first), "kept": [str(second)]}]},
    )

    assert response.status_code == 401
    assert first.exists()
