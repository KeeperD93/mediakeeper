"""A library and its folder are matched by name, in whatever alphabet they are named."""
import pytest

from models.playback_stats import LibraryCache
from services.stats_aggregator._helpers import _get_library_name_map, _normalize_library_name
from services.stats_collector import _match_library_name
from services.stats_collector._cache import libraries_by_name


@pytest.mark.asyncio
@pytest.mark.parametrize("said, shown", [
    ("Mangas & Animes", "Mangas & Animes"), ("mangasetanimes", "Mangas & Animes"), ("Series TV", "Séries TV"),
    ("映画", "映画"), ("Фильмы", "Фильмы"), ("アーカイブ", "アーカイブ"), ("🎬", "🎬"),
])
async def test_a_name_nobody_knows_stays_as_it_is(db_session, said, shown):
    """It used to join the last library whose name holds no letter from a to z."""
    db_session.add_all([
        LibraryCache(lib_id=str(rank), name=name) for rank, name in enumerate(("Mangas & Animes", "Séries TV", "映画", "ドラマ", "★"))
    ])
    await db_session.commit()
    assert _normalize_library_name(said, await _get_library_name_map(db_session)) == shown


@pytest.mark.parametrize("folder, library", [("ドラマ", "ドラマ"), ("アーカイブ", None), ("фильмы", "Фильмы")])
def test_a_folder_finds_its_library(folder, library):
    names = ("映画", "ドラマ", "Фильмы")
    aliases = {"by_id": {str(rank): name for rank, name in enumerate(names)}, "by_name": libraries_by_name(names)}
    name, _, matched = _match_library_name([{"Type": "Folder", "Name": folder, "Id": "9"}], aliases)
    assert (name, matched) == (library or folder, library is not None)


@pytest.mark.asyncio
@pytest.mark.parametrize("names", [("Disney", "Disney+"), ("Disney+", "Disney"), ("アニメ", "アニメ＋"), ("アニメ＋", "アニメ")])
async def test_two_names_a_sign_tells_apart_are_two_libraries(db_session, names):
    """Each keeps its own plays, and a folder that could be of either is given to neither."""
    db_session.add_all([LibraryCache(lib_id=str(rank), name=name) for rank, name in enumerate(names)])
    await db_session.commit()
    shown = await _get_library_name_map(db_session)
    aliases = {"by_id": {}, "by_name": libraries_by_name(names)}
    for name in names:
        assert _normalize_library_name(name, shown) == name
        assert _match_library_name([{"Type": "Folder", "Name": name, "Id": "9"}], aliases)[0::2] == (name, True)
    assert _normalize_library_name("DISNEY", shown) == "DISNEY"
    assert _match_library_name([{"Type": "Folder", "Name": "DISNEY", "Id": "9"}], aliases) == ("DISNEY", None, False)
