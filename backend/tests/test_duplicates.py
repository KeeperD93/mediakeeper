"""Duplicates screen: a copy is only deleted while another real one stays on the disk."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest
from _duplicates_bench import (
    copy,
    delete,
    leaving,
    link_folder,
    listed,
    media_root,
    media_server,
)
from _subtitle_fakes import _FakeResponse

from services import duplicates
from services.emby import library as emby_library

# The most a test may wait for requests that run side by side: one that never
# comes back must fail the test, not freeze the whole run.
SIDE_BY_SIDE_S = 5


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path)


async def test_the_last_copy_is_never_deleted(authed_client, media):
    first, second = copy(media, "A"), copy(media, "B")

    assert await delete(authed_client, second, first) == {"success": True}
    # What a page opened before that deletion still asks for.
    assert await delete(authed_client, first, second) == {"error": "no_other_copy"}

    assert first.read_text() == "A"
    assert not second.exists()


async def test_two_requests_at_once_leave_one_copy(authed_client, media, monkeypatch):
    first, second = copy(media, "A"), copy(media, "B")
    delete_file = duplicates.delete_file

    async def slow_delete(*asked):
        await asyncio.sleep(0.05)
        return await delete_file(*asked)

    monkeypatch.setattr(duplicates, "delete_file", slow_delete)

    async with asyncio.timeout(SIDE_BY_SIDE_S):
        results = await asyncio.gather(
            delete(authed_client, first, second), delete(authed_client, second, first),
        )

    assert sorted(results, key=str) == [{"error": "no_other_copy"}, {"success": True}]
    assert len(list(media.rglob("*.mkv"))) == 1


async def test_the_version_chosen_to_stay_is_the_one_checked(authed_client, media):
    """Asked to keep a version gone since: the two others stay."""
    gone, second, third = media / "A" / "Test Movie.mkv", copy(media, "B"), copy(media, "C")

    response = await authed_client.post("/api/duplicates/delete", json={"for_good": True, "copies": [
        leaving(path, gone) for path in (second, third)
    ]})

    assert response.json() == {"results": [{"error": "no_other_copy"}, {"error": "no_other_copy"}]}
    assert second.exists() and third.exists()


@pytest.mark.parametrize("link", ["hard link", "linked folder"])
async def test_two_names_of_one_file_are_not_two_copies(authed_client, media, monkeypatch, link):
    movie = copy(media, "Films")
    if link == "hard link":
        other = media / "Films" / "Same Movie.mkv"
        os.link(movie, other)
    else:
        link_folder(media / "Noel", movie.parent)
        other = media / "Noel" / movie.name
    media_server(monkeypatch, other, movie)

    assert await listed(authed_client) == []
    assert await delete(authed_client, other, movie) == {"error": "no_other_copy"}
    assert await delete(authed_client, movie, other) == {"error": "no_other_copy"}

    assert movie.read_text() == "Films"
    assert other.exists()


async def test_a_link_never_stands_for_its_file_in_the_list(authed_client, media, monkeypatch):
    movie, second = copy(media, "Films"), copy(media, "Other")
    link_folder(media / "Noel", movie.parent)
    media_server(monkeypatch, media / "Noel" / movie.name, movie, second)

    assert await listed(authed_client) == [[str(movie), str(second)]]


async def test_a_disc_folder_is_no_other_copy_of_what_it_holds(authed_client, media):
    movie = copy(media, "Test Movie (2020)")

    assert await delete(authed_client, movie.parent, movie) == {"error": "no_other_copy"}
    assert await delete(authed_client, movie, movie.parent) == {"error": "no_other_copy"}

    assert movie.exists()


async def test_a_disc_folder_may_be_the_version_that_stays(authed_client, media):
    movie = copy(media, "A")
    copy(media, "Disc", name="movie.nfo")
    disc = media / "Disc"

    # Nothing to watch in there yet.
    assert await delete(authed_client, movie, disc) == {"error": "no_other_copy"}
    copy(media, "Disc/VIDEO_TS", "x" * 50, name="VTS_01_1.VOB")
    assert await delete(authed_client, movie, disc, kept_size=500) == {"error": "copy_changed"}
    assert await delete(authed_client, movie, disc, kept_size=50) == {"success": True}


async def test_an_empty_file_is_no_copy_but_may_be_deleted(authed_client, media):
    movie, empty = copy(media, "A"), copy(media, "B", content="")

    assert await delete(authed_client, movie, empty) == {"error": "no_other_copy"}
    assert await delete(authed_client, empty, movie) == {"success": True}

    assert movie.exists() and not empty.exists()


async def test_what_cannot_be_checked_is_never_deleted(authed_client, media, tmp_path, monkeypatch):
    movie, unreadable = copy(media, "A"), copy(media, "B")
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
        assert await delete(authed_client, movie, "/server/films/Test Movie.mkv") == {"error": "copy_not_verified"}
        assert await delete(authed_client, movie, elsewhere) == {"error": "copy_not_verified"}
        assert await delete(authed_client, movie, unreadable) == {"error": "copy_not_verified"}
        assert await delete(authed_client, unreadable, movie) == {"error": "copy_not_verified"}
        assert await delete(authed_client, elsewhere, movie) == {"error": "path_not_allowed"}
        assert await delete(authed_client, media / "gone.mkv", movie) == {"error": "not_found"}

    assert movie.exists() and unreadable.exists() and elsewhere.exists()


async def test_a_deletion_empties_the_list_kept_in_memory(authed_client, media, monkeypatch):
    first, second, third = (copy(media, folder) for folder in "ABC")
    # It has not noticed the deletion yet: it still names the three files.
    media_server(monkeypatch, first, second, third)
    assert await listed(authed_client) == [[str(first), str(second), str(third)]]

    await delete(authed_client, third, first, second)
    assert await listed(authed_client) == [[str(first), str(second)]]
    assert (await authed_client.get("/api/duplicates/count")).json()["count"] == 1

    await delete(authed_client, second, first)
    assert await listed(authed_client) == []
    assert (await authed_client.get("/api/duplicates/count")).json()["count"] == 0


async def test_a_list_asked_before_a_deletion_is_not_kept_after_it(authed_client, media, monkeypatch):
    first, second = copy(media, "A"), copy(media, "B")
    asked, answer = asyncio.Event(), asyncio.Event()

    async def before_answer():
        asked.set()
        await answer.wait()

    media_server(monkeypatch, first, second, before_answer=before_answer)
    real_copies = duplicates._with_real_copies
    monkeypatch.setattr(duplicates, "_with_real_copies", lambda items: items)  # read before the deletion
    async with asyncio.timeout(SIDE_BY_SIDE_S):
        slow_list = asyncio.create_task(listed(authed_client))
        await asked.wait()
        await delete(authed_client, second, first)
        answer.set()
        await slow_list
    monkeypatch.setattr(duplicates, "_with_real_copies", real_copies)

    assert await listed(authed_client) == []


async def test_paths_unknown_here_stay_listed(authed_client, media, monkeypatch):
    """Nothing the media server names is on this disk: that says nothing of the files."""
    named = ["/server/films/a.mkv", str(media / "never mounted" / "b.mkv")]
    media_server(monkeypatch, *named)

    assert await listed(authed_client) == [named]


async def test_the_list_is_kept_until_asked_again(authed_client, media, monkeypatch):
    first, second = copy(media, "A"), copy(media, "B")
    media_server(monkeypatch, first, second)
    both = [[str(first), str(second)]]
    assert await listed(authed_client) == both

    media_server(monkeypatch)

    assert await listed(authed_client) == both
    assert await listed(authed_client, "?force=true") == []


@pytest.mark.parametrize("status", [503, 401, 200, None], ids=["starting", "refused", "a proxy", "stopped"])
async def test_no_answer_is_not_no_duplicate(authed_client, media, monkeypatch, status):
    """The dashboard said 0 while the media server was down, and for five minutes more."""
    class Client:
        async def get(self, *_args, **_kwargs):
            if status is None:
                raise OSError
            return _FakeResponse(status, ["welcome"])

    async def config(_db):
        return "http://emby.test", "k"

    monkeypatch.setattr(emby_library, "get_internal_client", lambda: Client())
    monkeypatch.setattr(emby_library, "_get_emby_config", config)
    assert (await authed_client.get("/api/duplicates/count")).json()["count"] is None
    assert (await authed_client.get("/api/duplicates")).json() == []

    media_server(monkeypatch, copy(media, "a", "same"), copy(media, "b", "same"))
    assert (await authed_client.get("/api/duplicates/count")).json()["count"] == 1


async def test_the_request_names_what_stays(authed_client, media):
    movie = copy(media, "A")
    nothing_named = {key: value for key, value in leaving(movie).items() if key != "kept"}
    for copies in ([], [nothing_named], [leaving(movie)], [leaving(movie, kept=["/b.mkv"])]):
        response = await authed_client.post("/api/duplicates/delete", json={"copies": copies, "for_good": True})
        assert response.status_code == 422
    assert movie.exists()


async def test_the_request_says_what_was_promised(authed_client, media):
    """Gone for good, or kept in the trash: a page that says nothing of it was opened before the trash came."""
    movie, other = copy(media, "A"), copy(media, "B")

    response = await authed_client.post("/api/duplicates/delete", json={"copies": [leaving(movie, other)]})

    assert response.status_code == 422
    assert movie.exists()


async def test_deleting_a_copy_needs_a_sign_in(client, media):
    first, second = copy(media, "A"), copy(media, "B")

    response = await client.post(
        "/api/duplicates/delete", json={"copies": [leaving(first, second)], "for_good": True},
    )

    assert response.status_code == 401
    assert first.exists()
