"""A picture is as sharp as it is wide: a film without its black bars has fewer lines, not fewer details."""
import pytest
from _duplicates_bench import media_server_items, movie, titles
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from services.emby.streams import lines_of, resolution_of
from services.healthcheck._analyze import _analyze_item
from services.stats_import import import_jellystats_backup


def _picture(width: int | None, height: int | None) -> dict:
    return {"Type": "Video", "Width": width, "Height": height}


@pytest.mark.parametrize(("width", "height", "definition"), [
    (3840, 2160, "4K"), (3840, 2076, "4K"), (3840, 1600, "4K"), (4096, 1716, "4K"), (3840, 1392, "4K"),
    (1920, 1080, "1080p"), (1920, 800, "1080p"), (1904, 792, "1080p"), (1792, 1080, "1080p"), (1440, 1080, "1080p"),
    (1280, 720, "720p"), (1280, 536, "720p"), (960, 720, "720p"),
    (720, 576, "SD"), (1024, 428, "SD"),
    # Two pictures side by side, or one above the other.
    (3840, 1080, "1080p"), (1920, 1080, "1080p"), (1920, 2160, "4K"),
    # A server that does not say it all.
    (None, 1080, "1080p"), (1920, None, None), (None, None, None), (0, 0, None),
])
def test_the_definition_of_a_picture(width, height, definition):
    assert resolution_of(_picture(width, height)) == definition


async def test_two_copies_of_a_wide_film_are_told_apart(authed_client, monkeypatch):
    item = movie(1, "/media/wide.mkv", "/media/small.mkv", "/media/unknown.mkv")
    for source, size in zip(item["MediaSources"], [(3840, 1600), (1920, 1080), (None, None)], strict=True):
        source["MediaStreams"] = [_picture(*size)]
    media_server_items(monkeypatch, [item])

    [title] = await titles(authed_client)

    assert [(source["resolution"], source["height"]) for source in title["sources"]] == [("4K", 2160), ("1080p", 1080), ("N/A", 0)]


@pytest.mark.parametrize(("size", "told"), [((1280, 536), []), ((1024, 428), ["576p"]), ((720, 480), ["480p"])])
def test_a_wide_film_is_not_of_low_resolution(size, told):
    item = {"MediaSources": [{"MediaStreams": [_picture(*size), {"Type": "Audio"}]}]}

    assert [issue["detail"] for issue in _analyze_item(item, {}) if issue["type"] == "low_resolution"] == told


async def test_an_imported_play_of_a_wide_film(db_session):
    await import_jellystats_backup(db_session, {"jf_playback_activity": [{
        "Id": "uuid-1", "UserId": "EMBY-1", "UserName": "Alice", "NowPlayingItemId": "MOVIE-1", "NowPlayingItemName": "Test Movie",
        "PlaybackDuration": "7200", "ActivityDateInserted": "2026-03-07T22:00:00.000Z", "MediaStreams": [_picture(3840, 1600)],
    }]})

    assert (await db_session.scalars(select(PlaybackSession.resolution))).all() == ["4K"]


def test_the_lines_of_a_picture():
    assert [lines_of(_picture(*size)) for size in ((3840, 1600), (3840, 1080), (1440, 1080))] == [2160, 1080, 1080]
