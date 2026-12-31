"""What is written once a series made again was found under another name, and what a pass asks for it."""
from collections import Counter
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event, select, update

from models.healthcheck import HealthCheckResult
from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.audit import AdminAuditLog
from models.portal.removed_title import RemovedTitle
from tests._recreated_series_helpers import (
    held,
    histoire,
    history,
    next_pass,
    of_a_file,
    plays_of,
    read,
    server_of,
    shelve,
    story,
)
from tests._stats_recreated_helpers import _run
from tests._watch_measurement_helpers import T0

pytestmark = pytest.mark.asyncio
TRANSLATED = "La Série d'essai"


def _paper(number: int) -> str:
    return f"Paper {number}"


def _longer(number: int) -> float:
    return 1750.3 + 17 * number


def _asked(server) -> Counter[str]:
    """What the server was asked for, one after the other."""
    return Counter(
        "episodes" if "/Episodes" in call.args[0] else "search" if "SearchTerm" in call.kwargs["params"] else "ids"
        for call in server.get.await_args_list
    )


async def test_two_series_of_one_name_can_each_become_another(db_session):
    """Made again the same day: one former name leads to two series."""
    plays = [
        *plays_of("uk-old", range(1, 7), series_id="uk-old", title=_paper, seconds=_longer),
        *plays_of("us-old", range(1, 10), series_id="us-old", title=story, seconds=of_a_file),
    ]
    out = await next_pass(
        db_session, held("uk", range(1, 7), name="Test-Series (UK)", title=_paper, seconds=_longer),
        held("us", range(1, 10), name=TRANSLATED, title=histoire, seconds=of_a_file), plays=plays,
    )

    assert out["paired"] == 15
    assert sorted(move["to"] for move in out["renamed_series"]) == [TRANSLATED, "Test-Series (UK)"]
    assert {(key[:2], item[:3], name, series_id) for key, (item, name, series_id) in (await history(db_session)).items()} == {
        ("uk", "uk-", "Test-Series (UK)", "uk"), ("us", "us-", TRANSLATED, "us"),
    }


async def test_the_smaller_namesake_can_still_be_found(db_session):
    """Played before the plays kept their series: eight of the first, five of the other, that comes back an hour later."""
    first = held("us", range(1, 9), name=TRANSLATED, title=histoire, seconds=of_a_file)
    second = held("uk", range(1, 6), title=_paper, seconds=_longer)
    second["episodes"] = [{**episode, "ParentIndexNumber": 2} for episode in second["episodes"]]
    await next_pass(db_session, first, plays=[
        *plays_of("us-old", range(1, 9), title=story, seconds=of_a_file), *plays_of("uk-old", range(1, 6), season=2, title=_paper, seconds=_longer),
    ])
    assert {name for _, name, _ in (await history(db_session, "uk")).values()} == {"Test Series"}

    await next_pass(db_session, first, second)
    after = await history(db_session)
    assert {(item[:3], name) for item, name, _ in after.values()} == {("us-", TRANSLATED), ("uk-", "Test Series")}
    assert not any("old" in item for item, _, _ in after.values())


@pytest.mark.parametrize("numbered", [True, False], ids=["TMDB tells them apart", "nothing does"])
async def test_the_former_plays_of_the_series_that_stays_keep_its_name(db_session, numbered):
    """Watched, then deleted, before the plays kept their series. The other one was made again, and translated."""
    here = held("here", (6, 7), season=2, title=_paper, seconds=_longer, tmdb_id=222 if numbered else None)
    db_session.add(RemovedTitle(emby_item_id="old", tmdb_id=111, media_type="tv", title="Test Series"))
    kept = [
        *plays_of("here-gone", range(1, 6), title=_paper, seconds=_longer),
        *plays_of("here", (6, 7), season=2, series_id="here", title=_paper, seconds=_longer),
    ]
    before = {play.session_key: (play.item_id, play.series_name, play.series_id) for play in kept}
    await next_pass(db_session, here, held("new", range(1, 8), name=TRANSLATED, title=histoire, seconds=of_a_file), plays=[
        *kept, *plays_of("old", range(1, 8), series_id="old", title=story, seconds=of_a_file),
    ])

    assert await history(db_session, "here") == before
    # The one that stays could be the right one, without its episodes: nothing says it is not.
    assert {name for _, name, _ in (await history(db_session, "old")).values()} == {TRANSLATED if numbered else "Test Series"}


async def test_the_plays_under_its_id_follow_a_series_that_changed_name(db_session):
    """Two episodes were deleted since. A play of today, before the server changed the name, is of it as well."""
    plays = [
        *plays_of("old", range(1, 9), series_id="old", title=story, seconds=of_a_file), *plays_of("new", (1,), series_id="new", seconds=of_a_file),
    ]
    await next_pass(db_session, held("new", range(1, 7), name=TRANSLATED, title=histoire, seconds=of_a_file), plays=plays)
    after = await history(db_session)
    assert {(name, series_id) for _, name, series_id in after.values()} == {(TRANSLATED, "new")}
    assert [after[f"old-{n}"][0] for n in (7, 8)] == ["old-7", "old-8"]


async def test_a_series_that_comes_back_little_by_little_ends_whole(db_session):
    plays = plays_of("old", range(1, 25), series_id="old", title=story, seconds=of_a_file)
    for there, quiet in ((3, 0), (15, 0), (24, 1)):
        await next_pass(
            db_session, held("new", range(1, there + 1), name=TRANSLATED, title=histoire, seconds=of_a_file), plays=plays, quiet_readings=quiet,
        )
        plays = []
    assert await history(db_session) == {f"old-{n}": (f"new-{n}", TRANSLATED, "new") for n in range(1, 25)}


async def test_the_journal_says_what_told_each_series_and_puts_it_back(db_session):
    plays = [
        *plays_of("old", range(1, 7), series_id="old", title=story, seconds=of_a_file),
        *plays_of("same", range(1, 4), name="Other Series", title=_paper), *plays_of("twin", range(1, 4), name="Twin Series", title=_paper),
    ]
    db_session.add_all(plays)
    await db_session.flush()
    db_session.add_all(PlaybackCompletion(
        session_id=play.id, user_id="u1", user_name="User One", item_id=play.item_id, item_type="Episode", item_name=play.item_name,
        series_name=play.series_name, series_id=play.series_id, runtime_seconds=1400, watched_seconds=1400, completed_at=T0,
    ) for play in plays)
    await db_session.commit()

    async def state() -> list:
        return [
            (await db_session.execute(select(key, model.item_id, model.series_name, model.series_id).order_by(key))).all()
            for model, key in ((PlaybackSession, PlaybackSession.id), (PlaybackCompletion, PlaybackCompletion.session_id))
        ]

    before = await state()
    await next_pass(
        db_session, held("new", range(1, 7), name=TRANSLATED, title=histoire, seconds=of_a_file),
        held("same-new", range(1, 4), name="Other-Series", title=_paper),
        held("twin-new", range(1, 4), name="Twin Series", title=_paper), held("twin-other", range(1, 4), name="Twin Series", title=histoire),
    )
    entry = (await db_session.scalars(select(AdminAuditLog))).one()
    assert {(one["id"], one["by"], len(one["from"])) for one in entry.payload["found"]} == {
        ("new", "files", 6), ("same-new", "name", 3), ("twin-new", "titles", 3),
    }
    for column, moves in (
        ("item_id", [{"from": old, **move} for old, move in entry.payload["items"].items()]),
        ("series_name", entry.payload["series"]), ("series_id", entry.payload["series_ids"]),
    ):
        for move in moves:
            for model, key in ((PlaybackSession, PlaybackSession.id), (PlaybackCompletion, PlaybackCompletion.session_id)):
                await db_session.execute(update(model).where(key.in_(move["plays"])).values({column: move["from"]}))
    assert await state() == before


async def test_the_scans_of_a_series_follow_it_under_another_name(db_session):
    def scan(item_id: str, series_id: str, name: str) -> HealthCheckResult:
        return HealthCheckResult(item_id=item_id, item_name="Test", item_type="Episode", series_id=series_id, series_name=name, severity="info")

    db_session.add_all([
        scan("old-1", "old", "Test Series"), scan("old-9", "old", "Test Series"), scan("here-1", "here", "Test Series"), scan("else-1", "old", "Else"),
    ])
    await next_pass(
        db_session, held("new", range(1, 7), name=TRANSLATED, title=histoire, seconds=of_a_file), held("here", range(1, 7), title=_paper, seconds=_longer),
        plays=plays_of("old", range(1, 7), series_id="old", title=story, seconds=of_a_file),
    )
    scans = await db_session.execute(select(HealthCheckResult.item_id, HealthCheckResult.series_id))
    assert dict(scans.all()) == {"new-1": "new", "old-9": "new", "here-1": "here", "else-1": "old"}


async def test_the_scans_of_the_series_that_took_the_former_id_stay(db_session):
    """Installed again, the server gave « 500 » to the other series of that name."""
    def scan(item_id: str) -> HealthCheckResult:
        return HealthCheckResult(item_id=item_id, item_name="Test", item_type="Episode", series_id="500", series_name="Test Series", severity="info")

    db_session.add_all([scan("500-1"), scan("old-1"), scan("old-9")])
    await next_pass(
        db_session, held("500", range(1, 7), title=_paper, seconds=_longer), held("501", range(1, 7), title=story, seconds=of_a_file),
        plays=plays_of("old", range(1, 7), series_id="500", title=story, seconds=of_a_file),
    )
    scans = await db_session.execute(select(HealthCheckResult.item_id, HealthCheckResult.series_id))
    assert dict(scans.all()) == {"500-1": "500", "501-1": "501", "old-9": "501"}


async def test_an_episode_found_in_one_series_does_not_follow_another(db_session):
    """Two copies, and two names for the id played: its last episode was watched under that of the second one."""
    plays = [
        *plays_of("late", (5,), name="Former Series", series_id="old", title=story), *plays_of("old", range(1, 5), series_id="old", title=story),
    ]
    await next_pass(db_session, held("new", range(1, 6), title=story), held("copy", range(1, 6), name="Former Series", title=story), plays=plays)
    after = await history(db_session)
    assert after["late-5"] == ("copy-5", "Former Series", "copy")
    assert {after[f"old-{n}"] for n in range(1, 5)} == {(f"new-{n}", "Test Series", "new") for n in range(1, 5)}


@pytest.mark.parametrize("silent_on", ["/Episodes", "Ids"], ids=["its episodes", "its name"])
async def test_a_series_the_server_fails_on_waits_for_the_next_pass(db_session, silent_on):
    """Its plays would keep the former name for good: nothing looks again at an id that is there."""
    library = held("new", range(1, 7), name=TRANSLATED, title=histoire, seconds=of_a_file)
    await shelve(db_session, library)
    await read(db_session)
    db_session.add_all(plays_of("old", range(1, 7), title=story, seconds=of_a_file))
    await db_session.commit()
    server = server_of(library)
    answer = server.get.side_effect

    async def get(url, params=None, headers=None):
        if silent_on in url or (params or {}).get(silent_on) == "new":
            raise TimeoutError
        return await answer(url, params=params, headers=headers)

    server.get = AsyncMock(side_effect=get)
    out = await _run(db_session, server, apply=True)
    assert (out["applied"], len(out["unanswered"])) == (False, 6)
    assert (await next_pass(db_session, library))["paired"] == 6


async def test_the_server_has_the_last_word(db_session):
    """Other files took the place of most of those the libraries listed, since they were read."""
    await shelve(db_session, held("new", range(1, 7), name=TRANSLATED, title=histoire, seconds=of_a_file))
    await read(db_session)
    db_session.add_all(plays_of("old", range(1, 7), title=story, seconds=of_a_file))
    await db_session.commit()
    out = await _run(db_session, server_of(
        held("new", range(1, 7), name=TRANSLATED, title=histoire, seconds=lambda n: of_a_file(n) if n < 3 else _longer(n)),
    ), apply=True)
    assert (out["paired"], out["applied"]) == (0, False)


@pytest.mark.parametrize("gone", [2, 60])
async def test_a_series_left_aside_costs_one_question_and_no_more_reading(db_session, gone):
    """Each pass looks for it again, for ever: its namesakes and its neighbours are judged on what the libraries hold."""
    plays = [play for g in range(gone) for play in plays_of(f"old{g}", range(1, 7), name=f"Test {g}", title=story, seconds=of_a_file)]
    library = [
        series for g in range(gone) for series in (
            held(f"twin{g}", range(1, 7), name=f"Test {g}", title=histoire, seconds=_longer),
            held(f"other{g}", range(1, 7), name=f"Test-{g}", title=_paper, seconds=_longer),
            held(f"near{g}", range(1, 30), name=f"Test {g}: Origins", title=_paper, seconds=lambda n: of_a_file(n) + 0.3),
        )
    ]
    await shelve(db_session, *library)
    await read(db_session)
    db_session.add_all(plays)
    await db_session.commit()
    server, read_from_the_database = server_of(*library), []
    engine = db_session.bind.sync_engine
    event.listen(engine, "before_cursor_execute", note := lambda *said: read_from_the_database.append(said[2]))
    try:
        out = await _run(db_session, server, apply=True)
    finally:
        event.remove(engine, "before_cursor_execute", note)

    assert out["paired"] == 0
    assert (_asked(server)["search"], _asked(server)["episodes"]) == (gone, 0)
    assert len(read_from_the_database) <= 12
