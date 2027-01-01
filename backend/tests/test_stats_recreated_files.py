"""A series made again under another name, or next to a namesake: its files tell it, or its titles deny the other."""
from datetime import timedelta

import pytest
from sqlalchemy import update

from models.library_title import LibraryTitle
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from tests._recreated_series_helpers import (
    MINUTES,
    SHELVED_AT,
    held,
    histoire,
    history,
    next_pass,
    of_a_file,
    plays_of,
    read,
    relink,
    shelve,
    story,
)

pytestmark = pytest.mark.asyncio
TRANSLATED = "La Série d'essai"
EARLIER = SHELVED_AT - timedelta(hours=1)


async def _nothing_moves(db, plays, *library: dict, **reading) -> dict:
    kept = {play.session_key: (play.item_id, play.series_name, play.series_id) for play in plays}
    out = await next_pass(db, *library, plays=plays, **reading)
    assert (out["paired"], out["applied"]) == (0, False)
    assert await history(db) == kept
    return out


async def test_a_series_translated_is_known_by_its_files(db_session):
    """Neither its name nor the titles of its episodes are those that were played."""
    plays = plays_of("old", range(1, 7), series_id="old", title=story, seconds=of_a_file)
    out = await next_pass(db_session, held("new", range(1, 9), name=TRANSLATED, title=histoire, seconds=of_a_file), plays=plays)

    assert (out["paired"], out["skipped"]) == (6, 0)
    assert await history(db_session) == {f"old-{n}": (f"new-{n}", TRANSLATED, "new") for n in range(1, 7)}
    assert (await next_pass(db_session, held("new", range(1, 9), name=TRANSLATED, title=histoire, seconds=of_a_file)))["candidates"] == 0


@pytest.mark.parametrize(("original", "episodes", "paired"), [
    ("Test-Series", 4, 4), ("Test-Series", 3, 0), (None, 6, 6), (None, 5, 0),
], ids=["linked, four", "linked, three", "alone, six", "alone, five"])
async def test_a_name_the_server_links_to_the_one_played_needs_fewer_files(db_session, original, episodes, paired):
    """Any series of the libraries is compared: two of one format can hold a few files that last the same."""
    numbers = range(1, episodes + 1)
    out = await next_pass(
        db_session, held("new", numbers, name=TRANSLATED, original=original, title=histoire, seconds=of_a_file),
        plays=plays_of("old", numbers, title=story, seconds=of_a_file),
    )
    assert out["paired"] == paired


@pytest.mark.parametrize(("there", "paired"), [(4, 0), (6, 6)], ids=["a third", "half"])
async def test_a_part_of_the_episodes_is_no_series(db_session, there, paired):
    """« Test Series » is gone for good, twelve episodes watched: a short series made of its first ones is left."""
    out = await next_pass(
        db_session, held("mini", range(1, there + 1), name="Test Series: Origins", title=histoire, seconds=of_a_file),
        plays=plays_of("old", range(1, 13), title=story, seconds=of_a_file),
    )
    assert out["paired"] == paired
    assert {name for item, name, _ in (await history(db_session)).values() if item.startswith("old")} == {"Test Series"}


async def test_the_namesake_that_holds_the_files_is_the_one(db_session):
    """The other one lists none of the episodes played."""
    plays = plays_of("old", range(1, 9), title=story, seconds=of_a_file)
    out = await next_pass(
        db_session, held("1999", range(900, 960), season=21), held("2023", range(1, 9), title=histoire, seconds=of_a_file), plays=plays,
    )
    assert out["paired"] == 8
    assert {series_id for _, _, series_id in (await history(db_session)).values()} == {"2023"}


@pytest.mark.parametrize("known", ["copy", None])
async def test_between_two_copies_only_the_id_played_tells(db_session, known):
    plays = plays_of("old", range(1, 7), series_id=known, title=story, seconds=of_a_file)
    copies = [held(series_id, range(1, 7), name=TRANSLATED, title=histoire, seconds=of_a_file) for series_id in ("copy", "other")]
    out = await next_pass(db_session, *copies, plays=plays)
    assert out["paired"] == (6 if known else 0)
    assert {item.rsplit("-", 1)[0] for item, _, _ in (await history(db_session)).values()} == {known or "old"}


@pytest.mark.parametrize("today", [
    held("here", range(1, 13), season=3, title=lambda n: f"Return {n}", seconds=lambda n: 1500.3 + n),
    held("here", range(1, 7), title=lambda n: f"S01E{n:02d}", seconds=lambda n: MINUTES),
], ids=["it only misses the episodes played", "its files are not opened yet"])
async def test_the_series_that_still_bears_the_name_comes_first(db_session, today):
    """Another holds the same files, but this one said neither yes nor no."""
    copy = held("copy", range(1, 7), name=TRANSLATED, title=histoire, seconds=of_a_file)
    out = await _nothing_moves(db_session, plays_of("old", range(1, 7), title=story, seconds=of_a_file), today, copy)
    assert {title["reason"] for title in out["skipped_titles"]} <= {"episode_not_found", "title_uncertain"}


async def test_titles_tell_two_namesakes_when_they_deny_the_other(db_session):
    plays = plays_of("old", range(1, 4), title=story)
    out = await next_pass(db_session, held("new", range(1, 4), title=story), held("other", range(1, 4), title=histoire), plays=plays)
    assert out["paired"] == 3
    assert {series_id for _, _, series_id in (await history(db_session)).values()} == {"new"}


@pytest.mark.parametrize("original", [
    held("original", range(1, 5), title=story), held("original", range(1, 5), title=lambda n: f"S01E{n:02d}"),
    held("original", range(1, 9), season=2, title=histoire), held("original", ()),
], ids=["the same titles", "not described yet", "the episodes played were deleted", "empty"])
async def test_a_remake_of_the_same_titles_takes_nothing(db_session, original):
    remake = held("remake", range(1, 5), title=story, seconds=lambda n: MINUTES - 600)
    await _nothing_moves(db_session, plays_of("old", range(1, 5), title=story), original, remake)


async def test_tmdb_tells_two_namesakes_of_the_same_titles(db_session):
    db_session.add(RemovedTitle(emby_item_id="old", tmdb_id=111, media_type="tv", title="Test Series"))
    remake = held("remake", range(1, 5), title=story, seconds=lambda n: MINUTES - 600, tmdb_id=222)
    out = await next_pass(
        db_session, remake, held("new", range(1, 5), title=story, tmdb_id=111), plays=plays_of("old", range(1, 5), series_id="old", title=story),
    )
    assert out["paired"] == 4
    assert {series_id for _, _, series_id in (await history(db_session)).values()} == {"new"}


@pytest.mark.parametrize("numbered", [False, True])
async def test_an_id_given_since_to_a_namesake_of_the_same_titles_tells_nothing(db_session, numbered):
    """Installed again, the server gave « 500 » to the other series of that name: it is not the one played."""
    def held_now(series_id: str, tmdb_id: int, longer: float) -> dict:
        return held(series_id, (1, 2), title=story, seconds=lambda n: of_a_file(n) + longer, tmdb_id=tmdb_id if numbered else None)

    if numbered:
        db_session.add_all([
            RemovedTitle(emby_item_id="500", tmdb_id=111, media_type="tv", title="Test Series"),
            EmbyTmdbIndex(emby_item_id="500", tmdb_id=222, media_type="tv", title="Test Series"),
        ])
    await _nothing_moves(
        db_session, plays_of("old", (1,), series_id="500", title=story, seconds=of_a_file), held_now("500", 222, 300), held_now("501", 111, 0),
    )


async def test_a_namesake_the_libraries_do_not_list_yet_is_a_doubt(db_session):
    """It came since they were read."""
    old, new = held("other", range(1, 4), title=histoire), held("new", range(1, 4), title=story)
    await shelve(db_session, new, old)
    await read(db_session)
    out = await relink(db_session, plays_of("old", range(1, 4), title=story), new, old, held("just-came", range(1, 4), title=story))
    assert out["paired"] == 0


@pytest.mark.parametrize("reading", [
    {"quiet_readings": 0}, {"listed_at": None}, {"listed_at": None, "updated_at": None}, {"updated_at": None},
], ids=["titles came", "never read whole", "never read", "hidden from the page"])
async def test_nothing_is_guessed_while_titles_are_on_their_way(db_session, reading):
    """The right one can be missing, or bear the name of its folder for good."""
    plays = plays_of("old", range(1, 7), title=story, seconds=of_a_file)
    await _nothing_moves(db_session, plays, held("new", range(1, 7), name="Test.Series.2019.1080p", seconds=of_a_file), **reading)

    await next_pass(db_session, held("new", range(1, 7), name=TRANSLATED, title=histoire, seconds=of_a_file))
    assert {name for _, name, _ in (await history(db_session)).values()} == {TRANSLATED}


@pytest.mark.parametrize(("fields", "paired"), [
    ({}, 6), ({"quiet_readings": 0}, 0), ({"listed_at": EARLIER, "updated_at": EARLIER}, 0),
    ({"listed_at": EARLIER, "updated_at": EARLIER, "collection_type": "music"}, 6),
], ids=["at rest too", "it still grows", "it did not answer this time", "it holds no video"])
async def test_every_library_counts(db_session, fields, paired):
    await read(db_session, "more", **fields)
    plays = plays_of("old", range(1, 7), title=story, seconds=of_a_file)
    out = await next_pass(db_session, held("new", range(1, 7), name=TRANSLATED, title=histoire, seconds=of_a_file), plays=plays)
    assert out["paired"] == paired


@pytest.mark.parametrize("gone", [{"missed_readings": 1}, {"item_id": None}])
async def test_the_series_that_left_does_not_find_itself(db_session, gone):
    """The libraries remember for a week what is no longer there."""
    before, after = held("old", range(1, 7), title=story, seconds=of_a_file), held("new", range(1, 7), name=TRANSLATED, title=histoire, seconds=of_a_file)
    await shelve(db_session, before, after)
    await db_session.execute(update(LibraryTitle).where(LibraryTitle.series_id == "old").values(**gone))
    await read(db_session)
    out = await relink(db_session, plays_of("old", range(1, 7), series_id="old", title=story, seconds=of_a_file), after)
    assert out["paired"] == 6


def _other_story(number: int) -> str:
    return f"Other Story {number}"


async def test_what_was_deleted_from_the_series_that_stays_does_not_go_with_the_other(db_session):
    """Its own plays know its id, those of the one made again have none: the only id known is not theirs."""
    here = held("here", range(13, 25), title=_other_story, seconds=lambda n: of_a_file(n) + 7)
    deleted = plays_of("here-old", range(1, 13), series_id="here", title=_other_story, seconds=lambda n: of_a_file(n) + 0.7)
    await next_pass(
        db_session, here, held("new", range(1, 13), title=story, seconds=of_a_file),
        plays=[*deleted, *plays_of("old", range(1, 13), title=story, seconds=of_a_file)],
    )
    after = await history(db_session)
    assert {series_id for key, (_, _, series_id) in after.items() if key.startswith("old")} == {"new"}
    assert {item for key, (item, _, _) in after.items() if key.startswith("here")} == {f"here-old-{n}" for n in range(1, 13)}


async def test_next_to_a_namesake_a_title_is_not_enough_for_an_episode(db_session):
    """Two series of one name, with some titles in common: one was made again, and holds the files of its own."""
    plays = [
        *plays_of("old", range(1, 9), series_id="old", title=story, seconds=of_a_file),
        *plays_of("other-gone", (1, 2), title=story, seconds=lambda n: of_a_file(n) + 90),
    ]
    out = await next_pass(
        db_session, held("new", range(1, 9), title=story, seconds=of_a_file), held("other", range(3, 9), title=story, seconds=lambda n: of_a_file(n) + 90),
        plays=plays,
    )
    assert out["paired"] == 8
    assert {key for key, (item, _, _) in (await history(db_session)).items() if item.startswith("other-gone")} == {"other-gone-1", "other-gone-2"}


async def test_an_episode_of_another_title_stays_though_it_lasts_about_as_long(db_session):
    """Told by its titles from its namesake, or by its files under another name."""
    odd = plays_of("odd", (7,), title=_other_story, seconds=lambda n: of_a_file(n) + 0.5)
    out = await next_pass(
        db_session, held("new", range(1, 8), title=story, seconds=of_a_file), held("other", range(1, 8), title=histoire),
        plays=[*plays_of("old", range(1, 7), title=story, seconds=lambda n: of_a_file(n) + 0.1), *odd],
    )
    assert (out["paired"], (await history(db_session, "odd"))["odd-7"][0]) == (6, "odd-7")

    await next_pass(
        db_session, held("new", range(1, 8), title=story, seconds=of_a_file), held("other", range(1, 8), title=histoire),
        held("far", range(1, 8), name=TRANSLATED, title=histoire, seconds=lambda n: of_a_file(n) + 300), plays=[
            *plays_of("far-old", range(1, 7), name="Far Series", title=story, seconds=lambda n: of_a_file(n) + 300),
            *plays_of("far-odd", (7,), name="Far Series", title=_other_story, seconds=lambda n: of_a_file(n) + 300.5),
        ],
    )
    after = await history(db_session, "far")
    assert (after["far-old-1"][0], after["far-odd-7"]) == ("far-1", ("far-odd-7", "Far Series", None))
