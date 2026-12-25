"""The Surprise button sorts the titles by the numbers of their genres, whatever language Emby names them in."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal import available, surprise

ANIMATION, DOCUMENTARY, DRAMA = 16, 99, 18
_NAMES = {
    "en": {ANIMATION: "Animation", DOCUMENTARY: "Documentary", DRAMA: "Drama"},
    "fr": {ANIMATION: "Animation", DOCUMENTARY: "Documentaire", DRAMA: "Drame"},
    "ja": {ANIMATION: "アニメーション", DOCUMENTARY: "ドキュメンタリー", DRAMA: "ドラマ"},
}
# id: Emby type, genres.
_LIBRARY = {
    "film": ("Movie", [DRAMA]),
    "no-genre": ("Movie", []),
    "cartoon": ("Movie", [ANIMATION, DRAMA]),
    "film-doc": ("Movie", [DOCUMENTARY]),
    "cartoon-doc": ("Movie", [DOCUMENTARY, ANIMATION]),
    "show": ("Series", [DRAMA]),
    "anime": ("Series", [ANIMATION]),
    "show-doc": ("Series", [DRAMA, DOCUMENTARY]),
}
_EXPECTED = {
    "movie": {"film", "no-genre"},
    "animation": {"cartoon"},
    "tv": {"show"},
    "manga": {"anime"},
    "documentary": {"film-doc", "cartoon-doc", "show-doc"},
}


@pytest.fixture
def emby(monkeypatch):
    """An Emby whose genres are named in ``emby.language``. It knows no ``ExcludeGenres``."""
    server = MagicMock(language="en", library=dict(_LIBRARY), asked=[])

    async def get(_url, params, headers):
        server.asked.append(params)
        items = [
            {"Id": item_id, "Name": item_id, "Type": kind, "Genres": [_NAMES[server.language][number] for number in genres]}
            for item_id, (kind, genres) in server.library.items()
        ]
        if "Ids" in params:
            items = [item for item in items if item["Id"] in params["Ids"].split(",")]
        else:
            items = [item for item in items if item["Type"] in params["IncludeItemTypes"].split(",")]
        if "Genres" in params:
            items = [item for item in items if set(item["Genres"]) & set(params["Genres"].split("|"))]
        return MagicMock(status_code=200, json=lambda: {"Items": items[:int(params.get("Limit", 1000))]})

    source = {"source": "emby", "url": "http://emby.example.test", "api_key": "test-key"}
    monkeypatch.setattr(available, "get_active_media_source", AsyncMock(return_value=source))
    monkeypatch.setattr(available, "get_emby_server_id", AsyncMock(return_value="server"))
    monkeypatch.setattr(available, "get_internal_client", lambda: MagicMock(get=get))
    return server


async def _index(db, *ids, known=True):
    for number, item_id in enumerate(ids or _LIBRARY):
        kind, genres = _LIBRARY[item_id]
        db.add(EmbyTmdbIndex(
            emby_item_id=item_id, tmdb_id=1000 + number, media_type="movie" if kind == "Movie" else "tv",
            genre_ids=genres if known else None,
        ))
    await db.commit()


async def _drawn(db, kind, limit=50):
    pool = await surprise.get_surprise_pool(db, kind, limit)
    assert len({item["emby_item_id"] for item in pool}) == len(pool)
    return {item["emby_item_id"] for item in pool}


@pytest.mark.asyncio
@pytest.mark.parametrize("language", _NAMES)
async def test_each_title_is_in_its_own_tab_in_every_language(db_session, emby, language):
    emby.language = language
    await _index(db_session)

    assert {kind: await _drawn(db_session, kind) for kind in _EXPECTED} == _EXPECTED


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "fr"])
@pytest.mark.parametrize("indexed", [True, False])
async def test_the_names_serve_while_the_numbers_are_not_known(db_session, emby, language, indexed):
    emby.language = language
    if indexed:
        await _index(db_session, known=False)

    assert {kind: await _drawn(db_session, kind) for kind in _EXPECTED} == _EXPECTED


@pytest.mark.asyncio
async def test_a_title_without_a_number_is_drawn_next_to_the_others(db_session, emby):
    await _index(db_session, "film", "cartoon")

    assert await _drawn(db_session, "movie") == {"film", "no-genre"}


@pytest.mark.asyncio
async def test_the_numbers_win_over_the_names(db_session, emby):
    await _index(db_session)
    emby.library["film"] = ("Movie", [DOCUMENTARY])

    assert "film" not in await _drawn(db_session, "documentary")
    assert "film" in await _drawn(db_session, "movie")


@pytest.mark.asyncio
async def test_the_names_serve_for_a_title_tmdb_files_under_nothing(db_session, emby):
    db_session.add(EmbyTmdbIndex(emby_item_id="film-doc", tmdb_id=1, media_type="movie", genre_ids=[]))
    await db_session.commit()

    assert "film-doc" in await _drawn(db_session, "documentary")
    assert "film-doc" not in await _drawn(db_session, "movie")


@pytest.mark.asyncio
async def test_no_more_than_asked_and_never_a_title_twice(db_session, emby):
    emby.library = {f"film-{n}": ("Movie", [DRAMA]) for n in range(30)}
    for n in range(30):
        db_session.add(EmbyTmdbIndex(emby_item_id=f"film-{n}", tmdb_id=n + 1, media_type="movie", genre_ids=[DRAMA]))
    await db_session.commit()

    assert len(await _drawn(db_session, "movie", 10)) == 10
    assert len(await _drawn(db_session, "movie", 50)) == 30


@pytest.mark.asyncio
async def test_a_genre_is_not_taken_for_a_part_of_another(db_session, emby):
    # 10416 and 9916 hold the digits of the two that are looked for.
    db_session.add(EmbyTmdbIndex(emby_item_id="film", tmdb_id=1, media_type="movie", genre_ids=[10416, 9916, 1699]))
    await db_session.commit()

    assert await _drawn(db_session, "animation") == {"cartoon"}
    assert "film" in await _drawn(db_session, "movie")


@pytest.mark.asyncio
async def test_a_server_that_does_not_answer_gives_an_empty_pool(db_session, emby, monkeypatch):
    await _index(db_session)
    monkeypatch.setattr(available, "get_internal_client", lambda: MagicMock(get=AsyncMock(side_effect=OSError)))

    assert await surprise.get_surprise_pool(db_session, "movie") == []
