"""Functional HTTP tests for the mounted admin media routes.

These complement ``test_media_cycle20_error_codes.py`` (service/handler-level
error codes) and ``test_metadata_parse.py`` (pure parsers): here we exercise the
real ``/api/media`` routes end-to-end through the ``get_current_user`` auth
dependency, the ``get_request_locale`` dependency, the URL prefix and the
query-param wiring. The external services (TMDB, ffprobe, filesystem listing)
are stubbed so the tests pin the route plumbing, not the upstreams.
"""
from unittest.mock import AsyncMock

import pytest


# --- TMDB proxy routes (api/media/_tmdb.py) ---------------------------------


@pytest.mark.asyncio
async def test_tmdb_search_movie_route_forwards_query(authed_client, monkeypatch):
    stub = AsyncMock(return_value={"results": [{"id": 900001}]})
    monkeypatch.setattr("api.media._tmdb.search_movie", stub)

    r = await authed_client.get("/api/media/tmdb/search/movie", params={"q": "sample", "year": 2001})

    assert r.status_code == 200
    assert r.json() == {"results": [{"id": 900001}]}
    assert stub.call_args.args[0] == "sample"
    assert stub.call_args.kwargs == {"language": None, "year": 2001}


@pytest.mark.asyncio
async def test_tmdb_search_tv_route_forwards_query(authed_client, monkeypatch):
    stub = AsyncMock(return_value={"results": []})
    monkeypatch.setattr("api.media._tmdb.search_tv", stub)

    r = await authed_client.get("/api/media/tmdb/search/tv", params={"q": "test show", "language": "en"})

    assert r.status_code == 200
    assert stub.call_args.args[0] == "test show"
    assert stub.call_args.kwargs == {"language": "en", "year": None}


@pytest.mark.asyncio
async def test_tmdb_seasons_route_forwards_path_and_language(authed_client, monkeypatch):
    stub = AsyncMock(return_value={"seasons": []})
    monkeypatch.setattr("api.media._tmdb.get_tv_seasons", stub)

    r = await authed_client.get("/api/media/tmdb/tv/42/seasons", params={"language": "en"})

    assert r.status_code == 200
    assert stub.call_args.args[0] == 42
    assert stub.call_args.kwargs == {"language": "en"}


@pytest.mark.asyncio
async def test_tmdb_episodes_route_forwards_path(authed_client, monkeypatch):
    stub = AsyncMock(return_value={"episodes": []})
    monkeypatch.setattr("api.media._tmdb.get_season_episodes", stub)

    r = await authed_client.get("/api/media/tmdb/tv/42/season/2")

    assert r.status_code == 200
    assert stub.call_args.args[0] == 42
    assert stub.call_args.args[1] == 2
    assert stub.call_args.kwargs == {"language": None}


@pytest.mark.asyncio
async def test_tmdb_detail_route_threads_viewer_locale(authed_client, monkeypatch):
    stub = AsyncMock(return_value={"id": 900001, "title": "Sample Movie"})
    monkeypatch.setattr("api.media._tmdb.get_media_detail", stub)

    r = await authed_client.get(
        "/api/media/tmdb/detail/movie/900001",
        headers={"X-MK-Locale": "en"},
    )

    assert r.status_code == 200
    assert stub.call_args.args[0] == "movie"
    assert stub.call_args.args[1] == 900001
    assert stub.call_args.kwargs == {"locale": "en"}


@pytest.mark.asyncio
async def test_tmdb_detail_route_rejects_unknown_media_type(authed_client):
    # Route-level guard, distinct from the service-level failure tests.
    r = await authed_client.get("/api/media/tmdb/detail/book/1")

    assert r.status_code == 200
    assert r.json() == {"error": "invalid_media_type"}


@pytest.mark.asyncio
async def test_media_route_requires_authentication(client):
    # No login → the get_current_user dependency must reject the request.
    r = await client.get("/api/media/tmdb/search/movie", params={"q": "x"})

    assert r.status_code == 401


# --- Browse / listing routes (api/media/_browse.py) -------------------------


@pytest.mark.asyncio
async def test_rootpath_route_returns_configured_path(authed_client, monkeypatch):
    monkeypatch.setattr("api.media._browse.MEDIA_FOLDERS", {"movies": "/data/movies"})

    r = await authed_client.get("/api/media/rootpath/movies")

    assert r.status_code == 200
    assert r.json() == {"path": "/data/movies", "key": "movies"}


@pytest.mark.asyncio
async def test_browse_dirs_root_returns_browse_roots(authed_client, monkeypatch):
    roots = [{"name": "movies", "path": "/data/movies"}]
    monkeypatch.setattr("api.media._browse._get_browse_roots", lambda: roots)

    r = await authed_client.get("/api/media/browse-dirs", params={"path": "/"})

    assert r.status_code == 200
    assert r.json() == {"path": "/", "dirs": roots}


@pytest.mark.asyncio
async def test_browse_dirs_lists_visible_subdirs(authed_client, monkeypatch, tmp_path):
    (tmp_path / "alpha").mkdir()
    (tmp_path / "beta").mkdir()
    (tmp_path / ".hidden").mkdir()  # dot-prefixed → filtered out
    (tmp_path / "note.txt").write_text("x")  # file → not a directory

    monkeypatch.setattr(
        "api.media._browse._get_browse_roots",
        lambda: [{"name": tmp_path.name, "path": str(tmp_path)}],
    )

    r = await authed_client.get("/api/media/browse-dirs", params={"path": str(tmp_path)})

    assert r.status_code == 200
    names = {d["name"] for d in r.json()["dirs"]}
    assert names == {"alpha", "beta"}


@pytest.mark.asyncio
async def test_files_route_forwards_folder_and_subpath(authed_client, monkeypatch):
    stub = AsyncMock(return_value={"path": "movies/season1", "items": []})
    monkeypatch.setattr("api.media._browse.list_files", stub)

    r = await authed_client.get("/api/media/files/movies", params={"subpath": "season1"})

    assert r.status_code == 200
    assert r.json() == {"path": "movies/season1", "items": []}
    assert stub.call_args.args == ("movies", "season1")


# --- Metadata route (api/media/_metadata.py) --------------------------------


@pytest.mark.asyncio
async def test_metadata_route_assembles_track_lists(authed_client, monkeypatch, tmp_path):
    media_file = tmp_path / "movie.mkv"
    media_file.write_bytes(b"x")
    monkeypatch.setattr("api.media._metadata._ensure_within_media_roots", lambda _p: media_file)

    probe = AsyncMock(return_value=(
        {
            "format": {"size": "1048576", "duration": "3661.0", "bit_rate": "128000"},
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080, "bit_rate": "5000000"},
                {"codec_type": "audio", "codec_name": "aac", "channels": 6, "tags": {"language": "eng"}},
            ],
        },
        None,
    ))
    monkeypatch.setattr("api.media._metadata._run_ffprobe", probe)

    r = await authed_client.get("/api/media/metadata", params={"path": str(media_file)})

    assert r.status_code == 200
    body = r.json()
    assert len(body["video_tracks"]) == 1
    assert len(body["audio_tracks"]) == 1
    assert body["subtitle_tracks"] == []
    assert body["duration_seconds"] == 3661.0


@pytest.mark.parametrize(("described", "shown"), [
    # What ffprobe writes for each, in the order of a Dolby Vision file that also plays in HDR10.
    (["Mastering display metadata", "Content light level metadata", "DOVI configuration record"], "dolby_vision"),
    (["Mastering display metadata"], "hdr10"),
    (["HDR Dynamic Metadata SMPTE2094-40 (HDR10+)"], "hdr10_plus"),
    ([], ""),
])
def test_the_kind_of_hdr_is_the_richest_the_file_describes(described, shown):
    from api.media._metadata import _detect_hdr

    assert _detect_hdr({"side_data_list": [{"side_data_type": one} for one in described]}) == shown


@pytest.mark.asyncio
async def test_metadata_route_reports_missing_file(authed_client, monkeypatch, tmp_path):
    # Guard passes (returns a Path) but the file does not exist on disk.
    missing = tmp_path / "ghost.mkv"
    monkeypatch.setattr("api.media._metadata._ensure_within_media_roots", lambda _p: missing)

    r = await authed_client.get("/api/media/metadata", params={"path": str(missing)})

    assert r.status_code == 200
    assert r.json() == {"error": "file_not_found"}


# --- Categories (api/media/_categories.py) ----------------------------------


@pytest.fixture
def tabs(monkeypatch):
    """The tabs of the media manager, by the name each bears."""
    held = [{"key": "films", "label": "Films", "path": "/media/films"}]

    async def save(_db, categories):
        held[:] = categories

    monkeypatch.setattr("api.media._categories.get_categories", AsyncMock(side_effect=lambda _db: list(held)))
    monkeypatch.setattr("api.media._categories.save_categories", save)
    monkeypatch.setattr("api.media._categories._confine_browse_path", lambda path: path)
    return held


@pytest.mark.asyncio
async def test_a_tab_is_named_in_any_alphabet(authed_client, tabs):
    for label in ("映画", "Фильмы", "Films 4K"):
        answer = await authed_client.post("/api/media/categories", json={"label": label, "path": "/media/tab"})
        assert "error" not in answer.json(), label
    assert [tab["label"] for tab in tabs] == ["Films", "映画", "Фильмы", "Films 4K"]
    assert len({tab["key"] for tab in tabs}) == 4 and all(tab["key"].isascii() for tab in tabs)


@pytest.mark.asyncio
@pytest.mark.parametrize("held, asked", [("Films", "films !"), ("Séries", "Series"), ("映画", "映画"), ("Фильмы", "фильмы")])
async def test_two_tabs_do_not_share_a_name(authed_client, tabs, held, asked):
    tabs[:] = [{"key": "media", "label": held, "path": "/media/tab"}]
    answer = await authed_client.post("/api/media/categories", json={"label": asked, "path": "/media/other"})
    assert answer.json() == {"error": f"category_already_exists: {asked}"}
    assert len(tabs) == 1


# --- Categories reorder route -----------------------------------------------


@pytest.mark.asyncio
async def test_categories_reorder_persists_permutation(authed_client, monkeypatch):
    cats = [
        {"key": "films", "label": "Films", "path": "/m/films"},
        {"key": "series", "label": "Series", "path": "/m/series"},
        {"key": "telechargement", "label": "DL", "path": "/m/dl"},
    ]
    saved = {}

    async def _get(_db):
        return list(cats)

    async def _save(_db, new_cats):
        saved["cats"] = new_cats

    monkeypatch.setattr("api.media._categories.get_categories", _get)
    monkeypatch.setattr("api.media._categories.save_categories", _save)

    r = await authed_client.put(
        "/api/media/categories/order",
        json={"keys": ["telechargement", "films", "series"]},
    )

    assert r.status_code == 200
    assert [c["key"] for c in r.json()["categories"]] == ["telechargement", "films", "series"]
    # The full dicts (label/path) are preserved, only reordered by key.
    assert saved["cats"][0] == {"key": "telechargement", "label": "DL", "path": "/m/dl"}
    assert [c["key"] for c in saved["cats"]] == ["telechargement", "films", "series"]


@pytest.mark.asyncio
async def test_categories_reorder_rejects_key_set_mismatch(authed_client, monkeypatch):
    cats = [
        {"key": "films", "label": "F", "path": "/m/f"},
        {"key": "series", "label": "S", "path": "/m/s"},
    ]
    save = AsyncMock()

    async def _get(_db):
        return list(cats)

    monkeypatch.setattr("api.media._categories.get_categories", _get)
    monkeypatch.setattr("api.media._categories.save_categories", save)

    # An unknown key (or a missing one) must be rejected and never persisted.
    r = await authed_client.put("/api/media/categories/order", json={"keys": ["films", "ghost"]})

    assert r.status_code == 200
    assert r.json() == {"error": "category_set_mismatch"}
    save.assert_not_called()
