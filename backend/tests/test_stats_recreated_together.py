"""Plays that prove nothing alone are judged with the others of their series, and what a library says is only believed
of what the media server still knows."""
import pytest
from sqlalchemy import event

from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.stats_aggregator.recreated import _lookup, _pairing
from tests._recreated_series_helpers import (
    MINUTES,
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
from tests._stats_recreated_helpers import _episode, _run

pytestmark = pytest.mark.asyncio


def _before_and_since(**since) -> list:
    """Two episodes played before the plays kept the id of their series, and four since. None has a title of its own."""
    return [*plays_of("before", (1, 2), seconds=of_a_file), *plays_of("since", range(3, 7), series_id="old", seconds=of_a_file, **since)]


async def _items(db, start: str = "") -> set[str]:
    return {item for item, _, _ in (await history(db, start)).values()}


async def test_a_series_watched_again_before_the_pass_still_finds_all_its_plays(db_session):
    """Made again at five past eight, watched at twenty past, relinked at nine: its name then knows of two ids."""
    plays = [*_before_and_since(), *plays_of("new", (7,), series_id="new", seconds=of_a_file)]
    out = await next_pass(db_session, held("new", range(1, 9), seconds=of_a_file), plays=plays)
    assert (out["paired"], await _items(db_session)) == (6, {f"new-{n}" for n in range(1, 8)})


async def test_a_season_made_again_in_a_series_that_stays_finds_all_its_plays(db_session):
    """Its folder was renamed: the series keeps its id, and its episodes change theirs."""
    season = held("old", range(1, 9), seconds=of_a_file)
    for episode in season["episodes"]:
        episode["Id"] = f"again-{episode['IndexNumber']}"
    out = await next_pass(db_session, season, plays=_before_and_since())
    assert (out["paired"], await _items(db_session)) == (6, {f"again-{n}" for n in range(1, 7)})


@pytest.mark.parametrize("doubt", ["another id", "another number", "another length"])
async def test_plays_without_an_id_stay_when_they_can_be_of_another_series(db_session, doubt):
    plays, kept = _before_and_since(), {"before-1", "before-2"}
    if doubt == "another id":
        plays += plays_of("gone", (30,), series_id="gone", title=histoire)
    elif doubt == "another number":
        # Found by its name alone, TMDB tells which one they are of.
        db_session.add(RemovedTitle(emby_item_id="tmdb:222:testseries", tmdb_id=222, media_type="tv", title="Test Series"))
        for play in plays[:2]:
            play.series_id = "tmdb:222:testseries"
    else:
        for play in plays[:2]:
            play.duration_ticks += 90_000_000
    new = held("new", range(1, 9), seconds=of_a_file, tmdb_id=111)
    await next_pass(db_session, new, plays=[*plays, *plays_of("new", (7,), series_id="new", seconds=of_a_file)])
    assert await _items(db_session, "before") == kept
    assert await _items(db_session, "since") == {f"new-{n}" for n in range(3, 7)}


def _numbered_again(first: str, then: str) -> list:
    """One id under two numbers, watched under each."""
    return [_episode("a", "old", 1, 13, title=first), _episode("b", "old", 2, 1, title=then), _episode("c", "other", 2, 2)]


@pytest.mark.parametrize(("first", "expected"), [("Test Story 1", "new-1"), ("Test Story 13", "old")], ids=["the same", "another"])
async def test_an_episode_the_server_numbered_again_goes_if_it_is_one(db_session, first, expected):
    """The seasons were cut another way between two plays. Or installed again, the server gave its id to another episode."""
    await next_pass(
        db_session, held("new", (1, 2), season=2, title=story, seconds=lambda _: 1400), plays=_numbered_again(first, "Test Story 1"),
    )
    after = await history(db_session)
    assert (after["a"][0], after["b"][0], after["c"][0]) == (expected, expected, "new-2")


@pytest.mark.parametrize("listed", [None, {"updated_at": None}], ids=["whole", "never whole"])
async def test_a_series_gone_from_a_library_never_read_whole_is_not_still_there(db_session, listed):
    """Made again under the same name in another encoding, two episodes tell nothing but their titles. The library goes
    on holding the former one: one the server does not know."""
    former, new = held("old", (1, 2, 3), title=story), held("new", (1, 2, 3), title=story, seconds=lambda _: MINUTES - 300)
    await shelve(db_session, former, new)
    await read(db_session, **(listed or {}))
    out = await relink(db_session, plays_of("old", (1, 2), series_id="old", title=story), new)
    assert (out["paired"], await _items(db_session)) == (2, {"new-1", "new-2"})


async def test_a_number_the_index_kept_under_another_name_is_not_that_of_the_series(db_session):
    """Installed again, the server gave the series an id that the index still knows as another one's."""
    db_session.add_all([
        RemovedTitle(emby_item_id="old", tmdb_id=111, media_type="tv", title="Test Series"),
        EmbyTmdbIndex(emby_item_id="new", tmdb_id=777, media_type="tv", title="Another Series"),
    ])
    plays = plays_of("old", (1, 2), series_id="old", title=story)
    assert (await relink(db_session, plays, held("new", (1, 2), title=story, seconds=lambda _: MINUTES - 300)))["paired"] == 2


async def test_the_server_is_not_asked_about_an_id_of_ours(db_session):
    """It knows nothing of it."""
    db_session.add_all([
        *plays_of("ours", (1,), series_id="tmdb:111:testseries", title=story), *plays_of("old", (2,), series_id="old", title=story),
    ])
    await db_session.commit()
    await _run(db_session, server := server_of())
    asked = [params["Ids"] for call in server.get.await_args_list if "Ids" in (params := call.kwargs["params"])]
    assert asked == ["old-2,ours-1", "old"]


async def _titles_read(db, *library: dict, plays, **reading) -> tuple[dict, int]:
    """The answer, and how many times what the libraries hold of a series was read."""
    await shelve(db, *library)
    await read(db, **reading)
    db.add_all(plays)
    await db.commit()
    said, engine = [], db.bind.sync_engine
    event.listen(engine, "before_cursor_execute", note := lambda *args: said.append(args[2]))
    try:
        out = await _run(db, server_of(*library), apply=True)
    finally:
        event.remove(engine, "before_cursor_execute", note)
    return out, sum("library_titles.runtime_ticks" in statement and statement.startswith("SELECT") for statement in said)


async def test_what_the_libraries_hold_is_not_read_for_series_their_name_finds(db_session):
    """A disk changed, everything was made again: it would all be held at once, for nothing."""
    plays = [play for s in range(5) for play in plays_of(f"old{s}", range(1, 7), name=f"Test {s}", title=story, seconds=of_a_file)]
    library = [held(f"new{s}", range(1, 7), name=f"Test {s}", title=story, seconds=of_a_file) for s in range(5)]
    out, readings = await _titles_read(db_session, *library, plays=plays)
    assert (out["paired"], readings) == (30, 0)


async def test_the_lists_of_episodes_are_not_all_held_at_once(db_session, monkeypatch):
    """One is asked for again when it is needed after many others."""
    monkeypatch.setattr(_lookup, "LISTS_KEPT", 2)
    server = server_of(*(held(f"new{s}", (1, 2)) for s in range(4)))
    asked = _lookup.Server(server, "http://emby.test", "k")
    for s in (0, 0, 1, 2, 3, 3):
        assert (await asked.episodes(f"new{s}")).ids == {f"new{s}-1", f"new{s}-2"}
    assert server.get.await_count == 4
    assert (await asked.episodes("new0")).ids == {"new0-1", "new0-2"}
    assert server.get.await_count == 5


async def test_nothing_is_read_while_no_library_is_at_rest(db_session):
    plays = plays_of("old", range(1, 7), title=story, seconds=of_a_file)
    library = held("new", range(1, 7), name="Essai", title=histoire, seconds=of_a_file)
    out, readings = await _titles_read(db_session, library, plays=plays, quiet_readings=0)
    assert (out["paired"], readings) == (0, 0)


async def test_the_others_are_read_a_few_at_a_time(db_session, monkeypatch):
    monkeypatch.setattr(_pairing, "_AT_ONCE", 2)

    def lasting(s: int):
        return lambda n: of_a_file(n) + 120 * s

    plays = [play for s in range(5) for play in plays_of(f"old{s}", range(1, 7), name=f"Test {s}", title=story, seconds=lasting(s))]
    library = [held(f"new{s}", range(1, 7), name=f"Essai {s}", title=histoire, seconds=lasting(s)) for s in range(5)]
    out, readings = await _titles_read(db_session, *library, plays=plays)
    assert out["paired"] == 30
    assert {(key[:4], item[:4], name) for key, (item, name, _) in (await history(db_session)).items()} == {
        (f"old{s}", f"new{s}", f"Essai {s}") for s in range(5)
    }
    # Three times, for the files played, the series that hold them, those that bear their names, and the ids that left.
    assert readings == 12
