"""Two series of one name are two: what is known of the first proves nothing of the second, nor changes it."""
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from models.healthcheck import HealthCheckResult
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from tests._recreated_series_helpers import (
    MINUTES,
    held,
    history,
    of_a_file,
    plays_of,
    read,
    relink,
    server_of,
    shelve,
    story,
)
from tests._stats_recreated_helpers import _run

pytestmark = pytest.mark.asyncio


def _varied(number: int) -> float:
    return 1400 + 9 * number


def _untouched(plays) -> dict:
    return {play.session_key: (play.item_id, play.series_name, play.series_id) for play in plays}


async def _unchanged(db, plays, *library, **counts) -> None:
    before = _untouched(plays)
    out = await relink(db, plays, *library)
    assert (out["paired"], out["applied"]) == (0, False)
    assert await history(db) == before


async def test_the_titles_of_one_do_not_speak_for_the_other(db_session):
    """« Episode 3 » of the series that left, 45 minutes sharp, and the third one of the series made again, 45 minutes
    sharp too: they were judged together."""
    gone = plays_of("gone", range(1, 7), series_id="gone")
    kept = _untouched(gone)
    out = await relink(
        db_session, [*gone, *plays_of("old", range(1, 13), series_id="old", title=story)], held("new", range(1, 13), title=story),
    )

    assert out["paired"] == 12
    assert await history(db_session, "gone") == kept
    assert {series_id for _, _, series_id in (await history(db_session, "old")).values()} == {"new"}


@pytest.mark.parametrize(("today", "paired"), [(222, 0), (111, 4), (None, 4)], ids=["another number", "the same", "no number"])
@pytest.mark.parametrize("known_by", [RemovedTitle, EmbyTmdbIndex])
async def test_a_remake_of_the_same_titles_is_told_by_its_tmdb_number(db_session, known_by, today, paired):
    db_session.add(known_by(emby_item_id="old", tmdb_id=111, media_type="tv", title="Test-Series"))
    plays = plays_of("old", range(1, 5), series_id="old", title=story)
    out = await relink(db_session, plays, held("new", range(1, 5), title=story, seconds=lambda _: MINUTES - 600, tmdb_id=today))

    assert out["paired"] == paired
    assert {title["reason"] for title in out["skipped_titles"]} == ({"title_uncertain"} if not paired else set())


async def test_the_number_of_a_series_found_by_its_name_counts_too(db_session):
    db_session.add(RemovedTitle(emby_item_id="tmdb:111:testseries", tmdb_id=111, media_type="tv", title="Test Series"))
    plays = plays_of("old", range(1, 5), series_id="tmdb:111:testseries", title=story)
    await _unchanged(db_session, plays, held("new", range(1, 5), title=story, seconds=lambda _: MINUTES - 600, tmdb_id=222))


async def test_an_id_given_since_to_another_series_has_not_its_number(db_session):
    """Installed again, the server counts from one: « 500 » is another series, that the index knows."""
    db_session.add(EmbyTmdbIndex(emby_item_id="500", tmdb_id=777, media_type="tv", title="Another Series"))
    plays = plays_of("old", range(1, 5), series_id="500", title=story)
    assert (await relink(db_session, plays, held("new", range(1, 5), title=story, tmdb_id=111)))["paired"] == 4


@pytest.mark.parametrize("file", [None, "Test.Series.S01E{}.mkv"], ids=["by how long they last", "by their names"])
async def test_the_same_files_are_worth_more_than_a_number(db_session, file):
    """A folder is often renamed because it was taken for another series."""
    db_session.add(RemovedTitle(emby_item_id="old", tmdb_id=222, media_type="tv", title="Test Series"))
    numbers = range(1, 3) if file else range(1, 7)
    plays = plays_of("old", numbers, series_id="old", title=story, seconds=_varied)
    today = held("new", numbers, title=story, seconds=_varied, tmdb_id=111)
    for play, episode in zip(plays, today["episodes"], strict=True):
        if file:
            play.file_name = file.format(play.episode_number)
            episode["Path"] = f"/media/Test Series/{play.file_name}"
    assert (await relink(db_session, plays, today))["paired"] == len(numbers)


async def test_an_episode_of_two_series_is_left_aside(db_session):
    """One id, dealt twice by a server installed again, does not join the two series."""
    plays = [
        *plays_of("gone", range(1, 7), series_id="gone"), *plays_of("old", range(1, 7), series_id="old", title=story),
    ]
    twice = [play for play in plays if play.session_key in ("gone-6", "old-6")]
    for play in twice:
        play.item_id = "4521"
    out = await relink(db_session, plays, held("new", range(1, 7), title=story))

    assert out["paired"] == 5
    after = await history(db_session)
    # The rest of a series follows its id, once most of it is back.
    assert (after["gone-6"], after["old-6"]) == (("4521", "Test Series", "gone"), ("4521", "Test Series", "new"))
    assert all(item.startswith("gone") for key, (item, _, _) in after.items() if key.startswith("gone") and key != "gone-6")


async def test_without_an_id_an_episode_goes_with_the_only_one_known(db_session):
    """Those played before the plays kept their series: two untitled ones prove nothing alone."""
    plays = [
        *plays_of("before", (1, 2), seconds=_varied), *plays_of("since", range(3, 9), series_id="old", seconds=_varied),
    ]
    assert (await relink(db_session, plays, held("new", range(1, 9), seconds=_varied)))["paired"] == 8


async def test_an_id_of_ours_does_not_cut_a_series_in_two(db_session):
    plays = [
        *plays_of("ours", (1, 2), series_id="tmdb:111:testseries", seconds=_varied),
        *plays_of("since", range(3, 9), series_id="old", seconds=_varied),
    ]
    assert (await relink(db_session, plays, held("new", range(1, 9), seconds=_varied)))["paired"] == 8


@pytest.mark.parametrize("other_is", ["still there", "gone", "imported"])
async def test_without_an_id_an_episode_goes_with_nobody_when_two_are_known(db_session, other_is):
    """They could be of either: judged among themselves, two untitled ones stay."""
    other = plays_of("other", (9,), series_id=None if other_is == "imported" else "other", title=story)
    if other_is == "imported":
        other[0].session_key = "js_other"  # Its id is that of its series.
    await relink(
        db_session, [*plays_of("before", (1, 2), seconds=_varied), *other, *plays_of("since", range(3, 9), series_id="old", seconds=_varied)],
        held("new", range(1, 9), seconds=_varied), *([held("other", (9,), name="Other Series")] if other_is == "still there" else []),
    )
    after = await history(db_session)
    assert {after[f"before-{n}"][0] for n in (1, 2)} == {"before-1", "before-2"}
    assert {after[f"since-{n}"][0] for n in range(3, 9)} == {f"new-{n}" for n in range(3, 9)}


async def test_the_series_that_never_moved_keeps_its_name_its_id_and_its_scans(db_session):
    """The other one of that name was made again, and is spelled another way today."""
    here = held("here", (21, 22), name="Test Series (UK)", title=lambda n: f"Attic {n}")
    plays = [
        *plays_of("here", (21, 22), series_id="here", title=lambda n: f"Attic {n}"),
        # Watched, then deleted: before the plays kept their series, and since.
        *plays_of("here-gone", range(1, 5), title=lambda n: f"Cellar {n}"), *plays_of("here-left", (5, 6), series_id="here"),
    ]
    kept = _untouched(plays)
    db_session.add(HealthCheckResult(
        item_id="here-21", item_name="Attic 21", item_type="Episode", series_id="here", series_name="Test Series", severity="info",
    ))
    new = held("new", range(1, 7), name="Test-Series", title=story)
    await shelve(db_session, here, new)
    out = await relink(db_session, [*plays, *plays_of("old", range(1, 7), series_id="old", title=story)], here, new)

    assert out["paired"] == 6
    assert await history(db_session, "here") == kept
    assert set((await history(db_session, "old")).values()) == {(f"new-{n}", "Test-Series", "new") for n in range(1, 7)}
    assert (await db_session.execute(select(HealthCheckResult.series_id, HealthCheckResult.series_name))).all() == [("here", "Test Series")]


async def test_what_was_deleted_from_a_series_still_there_is_no_remake_of_it(db_session):
    """The remake took its name since, and its titles: one series is there under the id played, and it is not that one."""
    here = held("here", (21,), name="Test Series (1998)", title=story)
    remake = held("remake", range(1, 5), title=story, seconds=lambda _: MINUTES - 600)
    await shelve(db_session, here, remake)
    await _unchanged(db_session, plays_of("here", (1, 2, 3, 4, 21), series_id="here", title=story), here, remake)


async def test_the_scans_of_another_series_under_the_former_id_stay(db_session):
    """« 500 » was « Test Series », and has been « Another Series » since the server was installed again."""
    def scan(item_id: str, name: str) -> HealthCheckResult:
        return HealthCheckResult(item_id=item_id, item_name="Test", item_type="Episode", series_id="500", series_name=name, severity="info")

    db_session.add_all([scan("other-1", "Another Series"), scan("old-1", "Test Series"), scan("old-9", "Test Series")])
    out = await relink(db_session, plays_of("old", range(1, 4), series_id="500", title=story), held("812", range(1, 4), title=story))

    assert out["rewritten"]["healthcheck_series"] == 2
    scans = await db_session.execute(select(HealthCheckResult.item_id, HealthCheckResult.series_id))
    assert dict(scans.all()) == {"other-1": "500", "812-1": "812", "old-9": "812"}


async def test_a_series_made_again_twice_is_one_line(db_session):
    """What was deleted since the first time is under no id of today, but under the name of the series."""
    plays = [
        *plays_of("first", range(1, 21), series_id="first", title=story), *plays_of("second", range(21, 25), series_id="second", title=story),
    ]
    out = await relink(db_session, plays, held("third", range(21, 25), name="Test-Series", title=story))

    assert out["paired"] == 4
    assert {name for _, name, _ in (await history(db_session)).values()} == {"Test-Series"}


async def test_two_former_ids_can_lead_to_one_series(db_session):
    plays = [
        *plays_of("first", range(1, 6), series_id="first", title=story), *plays_of("second", range(4, 9), series_id="second", title=story),
    ]
    await relink(db_session, plays, held("third", range(1, 9), name="Test-Series", title=story))
    assert {(item[:5], name, series_id) for item, name, series_id in (await history(db_session)).values()} == {("third", "Test-Series", "third")}


async def test_a_play_that_comes_while_the_server_answers_follows_the_others(db_session):
    server = server_of(held("new", range(1, 7), name="Test-Series", title=story))
    answer = server.get.side_effect

    async def get(url, params=None, headers=None):
        if "/Episodes" in url:
            [late] = plays_of("old", (2,), series_id="old", title=story)
            late.session_key = "late"
            db_session.add(late)
            await db_session.commit()
        return await answer(url, params=params, headers=headers)

    server.get = AsyncMock(side_effect=get)
    db_session.add_all(plays_of("old", range(1, 7), series_id="old", title=story))
    await db_session.commit()
    await _run(db_session, server, apply=True)
    assert (await history(db_session))["late"] == ("new-2", "Test-Series", "new")


@pytest.mark.parametrize("name", ["Test Series", "La Série d'essai"])
async def test_no_connection_is_held_while_the_server_answers(db_session, name):
    library = held("new", range(1, 9), name=name, title=story, seconds=of_a_file)
    await shelve(db_session, library)
    await read(db_session)
    server = server_of(library)
    answer, held_during = server.get.side_effect, []

    async def get(url, params=None, headers=None):
        held_during.append(db_session.in_transaction())
        return await answer(url, params=params, headers=headers)

    server.get = AsyncMock(side_effect=get)
    db_session.add_all(plays_of("old", range(1, 9), title=story, seconds=of_a_file))
    await db_session.commit()
    assert (await _run(db_session, server))["paired"] == 8
    assert held_during and not any(held_during)
    assert await db_session.scalar(select(PlaybackSession.item_id)) == "old-1"
