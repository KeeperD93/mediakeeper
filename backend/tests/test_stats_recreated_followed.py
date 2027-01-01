"""The names a relink wrote, when the media server calls the series otherwise since, under the same ids."""
import pytest
from sqlalchemy import select, update

from models.library_title import LibraryTitle
from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.audit import AdminAuditLog
from services.portal.recalc_lock import recalculation
from services.stats_aggregator.recreated import _follow
from tests._recreated_series_helpers import (
    held,
    histoire,
    history,
    next_pass,
    of_a_file,
    plays_of,
    read,
    relink,
    server_of,
    shelve,
    story,
)
from tests._stats_recreated_helpers import _run
from tests._watch_measurement_helpers import T0

pytestmark = pytest.mark.asyncio
FOLDER = "Test.Series.2019.1080p"
NUMBERS = range(1, 8)


def _under(name: str, series_id: str = "new", *, title=story, seconds=of_a_file) -> dict:
    return held(series_id, range(1, 10), name=name, title=title, seconds=seconds)


def _seen(**fields) -> list[PlaybackSession]:
    return plays_of("old", NUMBERS, series_id="old", title=story, seconds=of_a_file, **fields)


async def _names(db, start: str = "") -> set[str]:
    return {name for _, name, _ in (await history(db, start)).values()}


@pytest.mark.parametrize(("shown", "title"), [(FOLDER, story), ("Another Series", histoire)], ids=["not recognised yet", "taken for another"])
async def test_a_name_put_right_since_reaches_the_plays_that_took_the_wrong_one(db_session, shown, title):
    """The administrator identifies the folder the day after: the ids stay, only the name changes. What was watched
    meanwhile under the wrong one follows too, or the series would be cut in two."""
    await next_pass(db_session, _under(shown, title=title), plays=_seen())
    assert await _names(db_session) == {shown}

    meanwhile = plays_of("new", (8,), name=shown, series_id="new", title=title, seconds=of_a_file)
    await next_pass(db_session, _under("Test Series"), plays=meanwhile)
    assert await history(db_session) == {
        **{f"old-{n}": (f"new-{n}", "Test Series", "new") for n in NUMBERS}, "new-8": ("new-8", "Test Series", "new"),
    }


async def test_the_titles_of_a_few_episodes_are_enough_to_follow(db_session):
    """Their ids already agree: two lengths alone would say nothing."""
    plays = plays_of("old", (1, 2), series_id="old", title=story, seconds=of_a_file)
    await next_pass(db_session, held("new", (1, 2), name="Test-Series", title=story, seconds=of_a_file), plays=plays)
    await next_pass(db_session, held("new", (1, 2), name="Test Series Revisited", title=story, seconds=of_a_file))
    assert await _names(db_session) == {"Test Series Revisited"}


async def test_a_spelling_put_right_since_is_followed_as_well(db_session):
    """Found again by its name alone, three episodes without a title of their own are enough."""
    plays = plays_of("old", (1, 2, 3), series_id="old", seconds=of_a_file)
    await next_pass(db_session, held("new", (1, 2, 3), name="Test.Series", seconds=of_a_file), plays=plays)
    assert await _names(db_session) == {"Test.Series"}
    await next_pass(db_session, held("new", (1, 2, 3), name="Test-Series", seconds=of_a_file))
    assert await _names(db_session) == {"Test-Series"}


@pytest.mark.parametrize("other", [
    held("new", range(1, 10), name="Another Series", title=lambda n: f"Another Story {n}", seconds=lambda n: of_a_file(n) + 40),
    held("new", range(1, 10), name="Another Series", seconds=lambda n: of_a_file(n) + 0.3),
    held("new", range(1, 10), name="Another Series", season=2, title=story, seconds=of_a_file),
], ids=["other episodes", "without titles, almost as long", "another season"])
async def test_an_id_given_since_to_another_series_takes_nobody_along(db_session, other):
    """Installed again, the server counts from one: that series and its episodes bear the ids of ours."""
    await next_pass(db_session, _under(FOLDER), plays=_seen())
    before = await history(db_session)
    await next_pass(db_session, other)
    assert await history(db_session) == before


async def test_a_library_that_is_still_read_says_nothing_yet(db_session):
    """Its titles can be those of before the server was installed again."""
    await next_pass(db_session, _under(FOLDER), plays=_seen())
    await next_pass(db_session, _under("Test Series"), quiet_readings=0)
    assert await _names(db_session) == {FOLDER}
    await next_pass(db_session, _under("Test Series"))
    assert await _names(db_session) == {"Test Series"}


async def test_an_id_that_is_no_series_any_more_gives_no_name(db_session):
    """The libraries were read a moment before the server was asked."""
    await next_pass(db_session, _under(FOLDER), plays=_seen())
    server = server_of(_under("Test Series"))
    answer = server.get.side_effect

    async def get(url, params=None, headers=None):
        said = await answer(url, params=params, headers=headers)
        items = said.json()["Items"]
        for item in items:
            item["Type"] = "Movie"
        said.json = lambda: {"Items": items}
        return said

    server.get.side_effect = get
    await _run(db_session, server, apply=True)
    assert await _names(db_session) == {FOLDER}


async def test_what_the_libraries_remember_of_episodes_gone_proves_nothing(db_session):
    await next_pass(db_session, _under(FOLDER), plays=_seen())
    await shelve(db_session, _under("Test Series"))
    await db_session.execute(update(LibraryTitle).values(missed_readings=1))
    await read(db_session)
    await relink(db_session, (), _under("Test Series"))
    assert await _names(db_session) == {FOLDER}


@pytest.mark.parametrize("name", ["Other Series", FOLDER], ids=["its own", "the one the relink wrote"])
async def test_a_series_no_relink_named_keeps_the_names_it_was_played_under(db_session, name):
    """Next to one that was, and that the server calls otherwise the same day."""
    other = held("other", NUMBERS, name="Other Series Revisited", title=histoire, seconds=lambda n: of_a_file(n) + 300)
    plays = plays_of("other", NUMBERS, name=name, series_id="other", title=histoire, seconds=lambda n: of_a_file(n) + 300)
    await next_pass(db_session, _under(FOLDER), other, plays=[*_seen(), *plays])
    await next_pass(db_session, _under("Test Series"), other)
    assert (await _names(db_session, "old"), await _names(db_session, "other")) == ({"Test Series"}, {name})


async def test_what_no_relink_named_is_not_even_compared(db_session, monkeypatch):
    """The language of a library was changed: each of its series is called otherwise than its plays, every hour."""
    await next_pass(db_session, _under("Test-Series"), plays=_seen())
    compared = []

    async def proved(_db, played, _names):
        compared.extend(played)
        return set()

    monkeypatch.setattr(_follow, "_proved", proved)
    other = held("other", NUMBERS, name="L'Autre Série", title=histoire, seconds=lambda n: of_a_file(n) + 300)
    plays = plays_of("other", NUMBERS, name="Other Series", series_id="other", title=histoire, seconds=lambda n: of_a_file(n) + 300)
    await next_pass(db_session, _under("Test-Series"), other, plays=plays)
    assert compared == []
    await next_pass(db_session, _under("Another Series"), other)
    assert compared == [("new", "Test-Series")]


async def test_plays_left_aside_under_that_name_do_not_follow_to_another(db_session):
    """Only spelt otherwise, the series took along all that bore its name: nothing proves that these are of it."""
    left = plays_of("left", (3, 4), title=histoire)
    await next_pass(db_session, _under("Test-Series"), plays=[*_seen(), *left])
    assert await _names(db_session) == {"Test-Series"}

    await next_pass(db_session, _under("Test Series!"))
    assert await _names(db_session) == {"Test Series!"}
    await next_pass(db_session, _under("Another Series"))
    assert (await _names(db_session, "old"), await _names(db_session, "left")) == ({"Another Series"}, {"Test Series!"})


async def test_what_followed_can_be_put_back(db_session):
    """Written down like the relink itself, the watched titles moved with their plays."""
    plays = _seen()
    db_session.add_all(plays)
    await db_session.flush()
    db_session.add_all(PlaybackCompletion(
        session_id=play.id, user_id="u1", user_name="User One", item_id=play.item_id, item_type="Episode", item_name=play.item_name,
        series_name=play.series_name, series_id=play.series_id, runtime_seconds=1400, watched_seconds=1400, completed_at=T0,
    ) for play in plays)
    await next_pass(db_session, _under(FOLDER))
    await next_pass(db_session, _under("Test Series Revisited"))
    assert set(await db_session.scalars(select(PlaybackCompletion.series_name))) == {"Test Series Revisited"}

    first, second = await db_session.scalars(select(AdminAuditLog.payload).order_by(AdminAuditLog.id))
    assert (second["items"], second["series_ids"], second["found"]) == ({}, [], [])
    for said, name in ((second, FOLDER), (first, "Test Series")):
        for move in said["series"]:
            await db_session.execute(update(PlaybackSession).where(PlaybackSession.id.in_(move["plays"])).values(series_name=move["from"]))
        assert await _names(db_session) == {name}


@pytest.mark.parametrize("name", ["Test Series", "Test\0 Series " + "é" * 600], ids=["short", "cut by the history"])
async def test_a_name_already_followed_is_written_once(db_session, name):
    for shown in (FOLDER, name, name, name):
        await next_pass(db_session, _under(shown), plays=_seen() if shown == FOLDER else ())
    assert len((await db_session.scalars(select(AdminAuditLog.id))).all()) == 2


async def test_a_recalculation_that_runs_puts_the_name_off(db_session):
    await next_pass(db_session, _under(FOLDER), plays=_seen())
    async with recalculation(db_session):
        await next_pass(db_session, _under("Test Series"))
    assert await _names(db_session) == {FOLDER}
    await next_pass(db_session, _under("Test Series"))
    assert await _names(db_session) == {"Test Series"}


async def test_looking_changes_no_name(db_session):
    await next_pass(db_session, _under(FOLDER), plays=_seen())
    await db_session.execute(update(LibraryTitle).values(series_key="testseries"))
    await db_session.commit()
    server = server_of(_under("Test Series"))
    await _run(db_session, server)
    assert await _names(db_session) == {FOLDER}
    await _run(db_session, server, apply=True)
    assert await _names(db_session) == {"Test Series"}
    # Each time which titles are there, then which series and under what name: nothing for those that changed it.
    assert server.get.await_count == 4


async def test_a_name_written_by_an_earlier_version_stays(db_session):
    """It relinked ten plays, and gave its name alone to two of them, of episodes deleted before: only eight would
    follow. Its journal listed the moves by the former name."""
    plays = [
        *plays_of("new", range(3, 11), name="Test-Series", series_id="new", title=story, seconds=of_a_file),
        *plays_of("lost", (1, 2), name="Test-Series", title=story, seconds=of_a_file),
    ]
    db_session.add_all(plays)
    await db_session.flush()
    db_session.add(AdminAuditLog(action="system.history_relinked", payload={
        "items": {}, "series": {"Test Series": {"to": "Test-Series", "plays": [play.id for play in plays]}}, "series_ids": [],
    }))
    await next_pass(db_session, held("new", range(3, 13), name="La Série d'essai", title=histoire, seconds=of_a_file))
    assert await _names(db_session) == {"Test-Series"}
