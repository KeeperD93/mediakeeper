"""The Health page: the problems of the libraries, one by one, then title by title."""
import json
from urllib.parse import quote

import pytest
from sqlalchemy import update

from core.pagination import encode_cursor
from models.healthcheck import HealthCheckResult
from models.settings import Setting
from services.healthcheck import run_healthcheck, scan
from services.scheduler._handlers import _handler_healthcheck
from tests._answering_services import (  # noqa: F401 -- fixture
    each_failure,
    services,
    shelf,
)

ISSUES, GROUPED, STATUS = "/api/healthcheck/issues", "/api/healthcheck/grouped", "/api/healthcheck/status"
SOUND = {"Type": "Audio", "Codec": "aac"}
PICTURE = {"Type": "Video", "Codec": "h264", "Height": 1080}


def _file(item_id: str, *tracks: dict, kind: str = "Movie", container: str = "mkv", **more) -> dict:
    return {
        "Id": item_id, "Type": kind, "Name": f"Test {item_id}", "ParentId": "films",
        "MediaSources": [{"Path": f"/media/{item_id}.{container}", "Container": container, "MediaStreams": list(tracks)}], **more,
    }


def _episode(number: int, *tracks: dict, **more) -> dict:
    of_the_series = {"SeriesId": "s1", "SeriesName": "Test Show", "ParentIndexNumber": 1, "IndexNumber": number}
    return _file(f"e{number}", *tracks, kind="Episode", **{"ParentId": "shows", **of_the_series, **more})


def _row(item_id: str, severity: str = "warning", *types: str, **more) -> HealthCheckResult:
    issues = [{"type": kind, "severity": severity, "detail": ""} for kind in types or ("low_bitrate",)]
    return HealthCheckResult(**{
        "item_id": item_id, "item_name": f"Test {item_id}", "item_type": "Movie", "severity": severity, "library_name": "Films",
        "issues": json.dumps(issues), "file_path": f"/media/{item_id}.mkv", **more,
    })


async def _keep(db, *rows: HealthCheckResult) -> None:
    for row in rows:  # one by one: they are numbered in this order
        db.add(row)
        await db.flush()
    await db.commit()


async def _open(client, page: str, **asked) -> dict:
    answer = await client.get(page, params=asked)
    assert answer.status_code == 200
    return answer.json()


async def _listed(client, **asked) -> list[str]:
    return [item["item_id"] for item in (await _open(client, ISSUES, **asked))["items"]]


async def test_what_a_scan_finds_is_shown(services, authed_client, db_session):
    small, old = PICTURE | {"Height": 480}, PICTURE | {"Codec": "wmv3"}
    services.gives |= {
        "/Library/VirtualFolders": [{"ItemId": "films", "Name": "Films"}, {"ItemId": "shows", "Name": "Shows"}],
        "/Items": shelf([
            _file("sound", PICTURE, SOUND), _file("mute", PICTURE), _episode(1, small, SOUND), _episode(2, old, SOUND, container="avi"),
        ]),
    }
    assert await run_healthcheck(db_session) == {"scanned": 4, "issues": 4}

    page = await _open(authed_client, ISSUES)
    assert (page["total"], page["has_more"], page["next_cursor"]) == (3, False, None)
    assert [(one["item_id"], one["severity"], one["library"], one["file_path"]) for one in page["items"]] == [
        ("mute", "critical", "Films", "/media/mute.mkv"), ("e2", "warning", "Shows", "/media/e2.avi"),
        ("e1", "info", "Shows", "/media/e1.mkv"),
    ]
    assert {issue["type"] for issue in page["items"][1]["issues"]} == {"obsolete_codec", "obsolete_container"}

    film, show = (await _open(authed_client, GROUPED))["items"]
    assert (film["title"], film["severity"], film["issue_count"], film["is_series"], film["library"]) == ("Test mute", "critical", 1, False, "Films")
    assert (show["title"], show["severity"], show["issue_count"], show["episode_count"], show["is_series"]) == ("Test Show", "warning", 3, 2, True)

    # What a click on each opens.
    [of_film] = (await _open(authed_client, f"/api/healthcheck/poster/movie/{film['item_id']}"))["items"]
    assert (of_film["item_id"], of_film["issues"][0]["type"]) == ("mute", "no_audio")
    of_show = (await _open(authed_client, f"/api/healthcheck/poster/series/{show['item_id']}"))["items"]
    assert sorted((one["season_num"], one["episode_num"], len(one["issues"])) for one in of_show) == [(1, 1, 1), (1, 2, 2)]


@each_failure
async def test_a_media_server_that_fails_leaves_what_was_found(services, authed_client, db_session, failure):
    """And the page says so, until a scan reads everything."""
    await _keep(db_session, _row("known"))
    services.gives |= {"/Library/VirtualFolders": failure, "/Items": failure}
    assert await run_healthcheck(db_session) == {"error": "scan_failed"}
    assert await _listed(authed_client) == ["known"]
    assert (await _open(authed_client, STATUS))["error"] == "scan_failed"

    services.gives["/Items"] = shelf([_file("mute", PICTURE)])
    await run_healthcheck(db_session)
    assert (await _listed(authed_client), (await _open(authed_client, STATUS))["error"]) == (["mute"], None)


@each_failure
async def test_a_scan_cut_halfway_takes_no_title_for_repaired(services, authed_client, db_session, failure):
    """Nor keeps half of what it found: what is shown is one scan, whole."""
    films = [_file(f"f{number:03}", PICTURE, *([] if number in (20, 120) else [SOUND])) for number in range(150)]
    services.gives["/Items"] = shelf(films)
    await run_healthcheck(db_session)
    films[30] = _file("f030", PICTURE)
    services.gives["/Items"] = shelf(films, after=100, then=failure)

    assert await run_healthcheck(db_session) == {"error": "scan_failed"}
    assert await _listed(authed_client) == ["f120", "f020"]
    state = await _open(authed_client, STATUS)
    assert (state["running"], state["error"], state["current_item"]) == (False, "scan_failed", "")


async def test_a_scan_without_a_media_server_says_so(services, authed_client, db_session):
    await db_session.execute(update(Setting).where(Setting.key == "emby.enabled").values(value="false"))
    await _keep(db_session, _row("known"))
    assert await run_healthcheck(db_session) == {"error": "no_source"}
    assert (await _open(authed_client, STATUS))["error"] == "no_source"
    assert await _listed(authed_client) == ["known"]


async def test_a_scan_that_cannot_even_begin_leaves_the_button_free(services, authed_client, db_session, monkeypatch):
    async def fails(_db):
        raise RuntimeError("synthetic failure")

    with monkeypatch.context() as meanwhile:
        meanwhile.setattr(scan, "_load_config", fails)
        assert await run_healthcheck(db_session) == {"error": "scan_failed"}
    services.gives["/Items"] = shelf([_file("mute", PICTURE)])
    assert await run_healthcheck(db_session) == {"scanned": 1, "issues": 1}


async def test_the_page_hears_of_a_scan_that_failed_in_another_process(services, authed_client, db_session, monkeypatch):
    """The scheduled one: its task ends in error too, and the memory of the pages holds nothing of it."""
    services.gives["/Items"] = 503
    with pytest.raises(RuntimeError):
        await _handler_healthcheck(db_session)
    monkeypatch.setitem(scan._scan_state, "error", None)
    assert (await _open(authed_client, STATUS))["error"] == "scan_failed"

    services.gives["/Items"] = shelf([])
    await _handler_healthcheck(db_session)
    assert (await _open(authed_client, STATUS))["error"] is None


async def test_nothing_was_ever_found(authed_client):
    assert await _open(authed_client, ISSUES) == {"items": [], "total": 0, "limit": 50, "next_cursor": None, "has_more": False}
    assert await _open(authed_client, GROUPED) == {"items": []}
    for kind in ("movie", "series", "season"):
        assert await _open(authed_client, f"/api/healthcheck/poster/{kind}/none") == {"items": []}


async def test_the_worst_problems_come_first_page_after_page(authed_client, db_session):
    """Then the last ones found. None comes twice, none is skipped."""
    levels = ["info", "critical", "warning", "info", "critical", "warning", "warning", "info"]
    await _keep(db_session, *(_row(str(number), level) for number, level in enumerate(levels)))

    pages, cursor = [], ""
    while cursor is not None:
        page = await _open(authed_client, ISSUES, limit=2, cursor=cursor)
        pages.append([item["item_id"] for item in page["items"]])
        assert (page["total"], page["has_more"]) == (8, len(pages) < 4)
        cursor = page["next_cursor"]
    assert pages == [["4", "1"], ["6", "5"], ["2", "7"], ["3", "0"]]


@pytest.mark.parametrize("cursor", ["nonsense", encode_cursor({"id": 2}), encode_cursor({"id": "x", "severity_rank": 0})])
async def test_a_cursor_that_means_nothing_opens_the_first_page(authed_client, db_session, cursor):
    await _keep(db_session, _row("1"), _row("2"))
    assert await _listed(authed_client, cursor=cursor) == ["2", "1"]


@pytest.mark.parametrize(("asked", "found"), [
    ({"severity": "critical"}, ["mute"]),
    ({"library": "Shows"}, ["old", "mute"]),
    ({"issue_type": "obsolete_codec"}, ["old"]),
    ({"extension": "avi"}, ["old"]),
    ({"library": "Shows", "severity": "warning"}, ["old"]),
    ({"library": "Shows", "extension": "mkv"}, ["mute"]),
    ({"severity": "info"}, []),
    # What a filter holds is read as it is written.
    ({"extension": "a_i"}, []), ({"issue_type": "%"}, []), ({"issue_type": "codec"}, []),
], ids=str)
async def test_the_filters_of_the_page(authed_client, db_session, asked, found):
    await _keep(
        db_session, _row("mute", "critical", "no_audio", library_name="Shows"), _row("small"),
        _row("old", "warning", "low_bitrate", "obsolete_codec", library_name="Shows", file_path="/media/Old.AVI"),
    )
    page = await _open(authed_client, ISSUES, **asked)
    assert (sorted(item["item_id"] for item in page["items"]), page["total"]) == (sorted(found), len(found))
    assert sorted(group["item_id"] for group in (await _open(authed_client, GROUPED, **asked))["items"]) == sorted(found)


async def test_a_title_counts_the_problems_of_the_kind_asked_for(authed_client, db_session):
    of_the_series = {"series_id": "s1", "series_name": "Test Show", "item_type": "Episode"}
    await _keep(
        db_session, _row("e1", "warning", "obsolete_codec", "low_bitrate", **of_the_series), _row("e2", "warning", **of_the_series),
        _row("e3", "warning", "obsolete_codec", **of_the_series),
    )
    [show] = (await _open(authed_client, GROUPED, issue_type="obsolete_codec"))["items"]
    assert (show["issue_count"], show["episode_count"]) == (2, 2)


async def test_the_titles_are_ranked_by_their_worst_problem(authed_client, db_session):
    """Then by how many they have, then by name, whatever its capitals."""
    show = {"series_id": "s1", "series_name": "Test Show", "item_type": "Episode"}
    await _keep(
        db_session, _row("b", item_name="Beta"), _row("a", item_name="alpha"),
        _row("two", "warning", "low_bitrate", "obsolete_codec"),
        _row("e1", "info", **show), _row("e2", "critical", **show), _row("small", "info", "low_resolution", "large_file", "hdr_no_sdr"),
    )
    groups = (await _open(authed_client, GROUPED))["items"]
    assert [(group["title"], group["severity"], group["issue_count"]) for group in groups] == [
        ("Test Show", "critical", 2), ("Test two", "warning", 2), ("alpha", "warning", 1), ("Beta", "warning", 1), ("Test small", "info", 3),
    ]


async def test_a_line_nobody_can_read_hides_no_other(authed_client, db_session):
    """Nor one of an older version, that told of missing subtitles here."""
    await _keep(
        db_session, _row("1"), _row("2", issues="{broken"), _row("3", "info", "no_subtitles"),
        _row("4", "warning", "no_subtitles", "low_bitrate"),
    )
    assert await _listed(authed_client) == ["4", "1"]
    groups = (await _open(authed_client, GROUPED))["items"]
    assert [(group["item_id"], group["issue_count"]) for group in groups] == [("1", 1), ("4", 1)]
    assert await _open(authed_client, "/api/healthcheck/poster/movie/2") == {"items": []}


async def _behind(client, group: dict) -> list[str]:
    """What a click on a title opens."""
    kind = "series" if group["is_series"] else "movie"
    address = f"/api/healthcheck/poster/{kind}/{quote(group['key'][2:], safe='')}"
    return sorted(item["item_id"] for item in (await _open(client, address))["items"])


async def test_a_series_without_an_id_opens_like_the_others(authed_client, db_session):
    """An older version kept none, nor does the media server give it each time. It is not mixed with the
    series of its name that has one."""
    await _keep(db_session, *(
        _row(item_id, series_id=series_id, series_name=name, item_type="Episode") for item_id, series_id, name in (
            ("e1", None, "Test Show"), ("e2", "", "Test Show"), ("e3", "s3", "Test Show"), ("e4", None, "Test/Show ?"),
        )
    ), _row("film"))
    groups = (await _open(authed_client, GROUPED))["items"]
    assert {group["key"]: await _behind(authed_client, group) for group in groups} == {
        "s:Test Show": ["e1", "e2"], "s:s3": ["e3"], "s:Test/Show ?": ["e4"], "m:film": ["film"],
    }


async def test_a_page_of_lines_nobody_shows_leads_to_the_next(authed_client, db_session):
    await _keep(
        db_session, _row("1"), _row("2", issues="{broken"), _row("3", "warning", "no_subtitles"), _row("4", "warning", "no_subtitles"),
        _row("5", "critical", "no_subtitles"), _row("6", "critical"),
    )
    found, cursor = [], ""
    while cursor is not None:
        page = await _open(authed_client, ISSUES, limit=2, cursor=cursor)
        assert page["has_more"] is (page["next_cursor"] is not None)
        found += [item["item_id"] for item in page["items"]]
        cursor = page["next_cursor"]
    assert found == ["6", "1"]


async def test_two_series_of_one_name_are_two_titles(authed_client, db_session):
    await _keep(db_session, *(
        _row(item_id, series_id=series_id, series_name="Test Show", item_type="Episode")
        for item_id, series_id in (("e1", "s1"), ("e2", "s2"), ("e3", "s2"))
    ))
    groups = (await _open(authed_client, GROUPED))["items"]
    assert [(group["item_id"], group["episode_count"]) for group in groups] == [("s2", 2), ("s1", 1)]
    of_one = (await _open(authed_client, "/api/healthcheck/poster/series/s2"))["items"]
    assert sorted(one["item_id"] for one in of_one) == ["e2", "e3"]
