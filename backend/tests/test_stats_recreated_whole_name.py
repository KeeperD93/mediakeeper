"""A series found again under another name, when some of its episodes had been deleted before: it stays one series."""
from datetime import UTC, datetime, timedelta

import pytest

from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.trophy_rules import load_player
from tests._full_recalc_helpers import hold, plan_of, said_of, two_players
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

pytestmark = pytest.mark.asyncio
TRANSLATED = "La Série d'essai"
FOLDER = "Test.Series.2019.1080p"


def _ten() -> list:
    """Ten episodes played. The first two were deleted before the plays kept the id of their series."""
    return [
        *plays_of("lost", (1, 2), title=story, seconds=of_a_file), *plays_of("old", range(3, 11), series_id="old", title=story, seconds=of_a_file),
    ]


def _today(name: str = TRANSLATED) -> dict:
    return held("new", range(3, 13), name=name, title=histoire, seconds=of_a_file)


def _paper(number: int) -> str:
    return f"Paper {number}"


async def _names(db, start: str = "") -> set[str]:
    return {name for _, name, _ in (await history(db, start)).values()}


async def test_the_episodes_deleted_before_take_the_name_along(db_session):
    """Nothing else bears it, and they stand where the series has lost its first ones. They take its id too, or nothing
    would say later that they are of it."""
    await next_pass(db_session, _today(), plays=_ten())
    after = await history(db_session)
    assert {name for _, name, _ in after.values()} == {TRANSLATED}
    assert [after[f"lost-{n}"] for n in (1, 2)] == [(f"lost-{n}", TRANSLATED, "new") for n in (1, 2)]


@pytest.mark.parametrize("again", ["Test-Series", "Test Series"], ids=["the spelling of the last ones", "that of the first ones"])
@pytest.mark.parametrize("given", [None, "old"])
async def test_those_that_bear_its_name_already_take_its_id_as_well(db_session, again, given):
    """The server had changed the spelling before it made the series again: the first five were watched under the one,
    the others under the other, and an episode of each was deleted."""
    plays = plays_of("old", range(1, 11), series_id=given, title=story, seconds=of_a_file)
    for play in plays[5:]:
        play.series_name = "Test-Series"
    left = [n for n in range(1, 13) if n not in (2, 7)]
    await next_pass(db_session, held("new", left, name=again, title=story, seconds=of_a_file), plays=plays)
    assert {(name, series_id) for _, name, series_id in (await history(db_session)).values()} == {(again, "new")}

    await next_pass(db_session, held("new", left, name=TRANSLATED, title=story, seconds=of_a_file))
    assert await _names(db_session) == {TRANSLATED}


async def test_when_no_name_changes_a_deleted_episode_is_left_alone(db_session):
    """Its series stays, and its files come back little by little under other ids. With the id of the series, the play of
    an episode only announced would be compared with the last ones, and stand against them."""
    def listed(*numbers: int) -> dict:
        today = held("old", (1, *numbers), seconds=of_a_file)
        for episode in today["episodes"]:
            episode["Id"] = f"back-{episode['IndexNumber']}"
        today["episodes"][0] |= {"LocationType": "Virtual", "RunTimeTicks": 24 * 60 * 10_000_000}
        return today

    plays = [*plays_of("lost", (1,), seconds=of_a_file), *plays_of("old", (4, 5, 6, 10, 12, 13), series_id="old", seconds=of_a_file)]
    await next_pass(db_session, listed(4, 5, 6), plays=plays)
    assert (await history(db_session, "lost"))["lost-1"] == ("lost-1", "Test Series", None)
    await next_pass(db_session, listed(4, 5, 6, 10, 12, 13))
    assert {item for item, _, _ in (await history(db_session, "old")).values()} == {f"back-{n}" for n in (4, 5, 6, 10, 12, 13)}


@pytest.mark.parametrize("names", [(TRANSLATED,), ("Test-Series", TRANSLATED)], ids=["translated", "spelt otherwise, translated since"])
async def test_a_day_of_it_still_counts_as_one(db_session, names):
    """Ten episodes in a day won a trophy, that a full recalculation would take back with its XP."""
    alice = (await two_players(db_session))["alice"]
    plays = _ten()
    for play in plays:
        start = datetime(2026, 3, 14, 10, tzinfo=UTC) + timedelta(minutes=25 * play.episode_number)
        play.user_id, play.user_name, play.measured = "emby-alice", "alice", True
        play.started_at, play.ended_at, play.last_seen_at, play.completed_at = start, start + timedelta(minutes=24), start, start
        play.watched_seconds = play.exclusive_seconds = 1400
        play.is_active = False
    await hold(db_session, alice, "absolute_binge_1")
    await next_pass(db_session, held("old", range(3, 13), title=story, seconds=of_a_file), plays=plays)
    assert said_of(await plan_of(db_session, alice), "absolute_binge_1") is None

    for name in names:
        await next_pass(db_session, _today(name))
        assert await _names(db_session) == {name}
        assert said_of(await plan_of(db_session, alice), "absolute_binge_1") is None


@pytest.mark.parametrize(("given", "to"), [("tmdb:777:testseries", (1, 2)), ("old", range(1, 8))], ids=["an id of ours", "that it had, half gone"])
async def test_the_episodes_deleted_before_keep_the_number_of_their_series(db_session, given, to):
    """What is known of a series by the id it had only answers for the name it had."""
    alice = (await two_players(db_session))["alice"]
    plays = plays_of("old", range(1, 14), title=story, seconds=of_a_file)
    for play in plays:
        play.user_id, play.user_name, play.measured = "emby-alice", "alice", True
        play.watched_seconds = play.exclusive_seconds = 1400
        play.started_at = play.ended_at = play.completed_at = datetime(2026, 3, 14, 10, tzinfo=UTC)
        play.series_id = given if play.episode_number in to else None
    db_session.add_all([
        RemovedTitle(emby_item_id=given, tmdb_id=777, media_type="tv", title="Test Series"),
        EmbyTmdbIndex(emby_item_id="new", tmdb_id=777, media_type="tv", title=TRANSLATED),
    ])
    await next_pass(db_session, held("new", range(5, 14), name=TRANSLATED, title=histoire, seconds=of_a_file), plays=plays)
    db_session.expire_all()
    player = await load_player(db_session, alice, ["decades_watched"])
    assert [player.series_number(play) for play in player.finished] == [777] * 13


@pytest.mark.parametrize(("numbers", "season"), [
    ((11, 12), 1), ((4, 5), 1), ((1, 2), 2), ((None, None), None),
], ids=["after its last one", "in the place of others", "another season", "without a number"])
async def test_what_may_never_have_been_of_it_keeps_the_former_name(db_session, numbers, season):
    """A longer series can have been played under that name, and nothing else would tell."""
    plays = [*_ten()[2:], *plays_of("lost", (20, 21), season=season or 1, title=_paper, seconds=of_a_file)]
    for play, number in zip(plays[-2:], numbers, strict=True):
        play.season_number, play.episode_number = season, number
    await next_pass(db_session, held("new", range(3, 11), name=TRANSLATED, title=histoire, seconds=of_a_file), plays=plays)
    assert (await _names(db_session, "old"), await _names(db_session, "lost")) == ({TRANSLATED}, {"Test Series"})


@pytest.mark.parametrize("namesake", ["in the history", "in a library that grows", "given by the server", "just come", "found again as well", "known of TMDB"])
async def test_next_to_a_namesake_they_keep_the_former_name(db_session, namesake):
    """They can be of either."""
    plays, library = _ten(), [_today()]
    other = held("other", range(1, 9), season=2, title=_paper, seconds=lambda n: of_a_file(n) + 400)
    if namesake == "in the history":
        plays += plays_of("gone", (1, 2), season=4, series_id="gone", title=_paper)
    elif namesake == "in a library that grows":
        await shelve(db_session, other, library_id="more")
        await read(db_session, "more", quiet_readings=0)
    elif namesake == "given by the server":
        for episode in other["episodes"]:
            episode["ParentIndexNumber"] = 1
        library.append(other)
    elif namesake == "just come":
        # The libraries do not list it yet, and TMDB says that it is not the one played.
        db_session.add(RemovedTitle(emby_item_id="old", tmdb_id=111, media_type="tv", title="Test Series"))
        await shelve(db_session, *library)
        await read(db_session)
        await relink(db_session, plays, *library, other | {"ProviderIds": {"Tmdb": "222"}})
        plays = []
    elif namesake == "found again as well":
        other["Name"] = "L'Autre Série"
        plays += plays_of("else", range(1, 9), season=2, series_id="gone", title=_paper, seconds=lambda n: of_a_file(n) + 400)
        library.append(other)
    else:
        db_session.add_all([
            RemovedTitle(emby_item_id="old", tmdb_id=111, media_type="tv", title="Test Series"),
            EmbyTmdbIndex(emby_item_id="other", tmdb_id=222, media_type="tv", title="Test Series"),
        ])
    await next_pass(db_session, *library, plays=plays)
    assert await _names(db_session, "old") == {TRANSLATED}
    assert await _names(db_session, "lost") == {"Test Series"}


async def test_what_another_series_had_under_the_same_id_stays_with_it(db_session):
    """The server was installed again between the two, and had dealt « old » to another before."""
    await next_pass(db_session, _today(), plays=[*_ten(), *plays_of("else", (1, 2), name="Other Series", series_id="old", title=_paper)])
    assert {(name, series_id) for _, name, series_id in (await history(db_session, "else")).values()} == {("Other Series", "old")}


async def test_what_was_watched_since_under_the_former_name_takes_the_new_one(db_session):
    """An episode that does not say its series, and one that does, gone by now."""
    since = [*plays_of("new", (5,), title=story, seconds=of_a_file), *plays_of("gone", (14,), series_id="new", title=story, seconds=of_a_file)]
    await next_pass(db_session, _today(), plays=[*_ten(), *since])
    assert await _names(db_session) == {TRANSLATED}


async def test_next_to_plays_of_another_series_found_again_they_keep_the_former_name(db_session):
    """Made again twice, and another one of its name translated too: what says nothing of its series is of either."""
    plays = [
        *plays_of("lost", (1, 2), title=story, seconds=of_a_file),
        *plays_of("old", range(3, 7), series_id="first", title=story, seconds=of_a_file),
        *plays_of("old", range(7, 11), series_id="second", title=story, seconds=of_a_file),
        *plays_of("else", range(1, 9), season=2, title=_paper, seconds=lambda n: of_a_file(n) + 400),
    ]
    other = held("other", range(1, 9), season=2, name="L'Autre Série", title=_paper, seconds=lambda n: of_a_file(n) + 400)
    await next_pass(db_session, _today() | {"OriginalTitle": "Test Series"}, other, plays=plays)
    assert (await _names(db_session, "old"), await _names(db_session, "else")) == ({TRANSLATED}, {"L'Autre Série"})
    assert await _names(db_session, "lost") == {"Test Series"}


async def test_a_play_of_a_namesake_that_comes_meanwhile_keeps_its_name(db_session):
    """Watched while the server answered: the history knew of a single series under that name."""
    await shelve(db_session, _today())
    await read(db_session)
    db_session.add_all(_ten())
    await db_session.commit()
    server = server_of(_today())
    answer = server.get.side_effect

    async def get(url, params=None, headers=None):
        if "/Episodes" in url:
            db_session.add_all(plays_of("late", (1,), series_id="late", title=_paper))
            await db_session.commit()
        return await answer(url, params=params, headers=headers)

    server.get.side_effect = get
    await _run(db_session, server, apply=True)
    assert (await _names(db_session, "late"), await _names(db_session, "lost")) == ({"Test Series"}, {TRANSLATED})


async def test_those_the_server_announces_without_a_file_are_deleted_as_well(db_session):
    """A library can show the episodes it lacks: the server lists them, and no file holds them."""
    await shelve(db_session, _today())
    await read(db_session)
    announced = held("new", range(1, 13), name=TRANSLATED, title=histoire, seconds=of_a_file)
    for episode in announced["episodes"][:2]:
        episode |= {"LocationType": "Virtual", "RunTimeTicks": 24 * 60 * 10_000_000}
    db_session.add_all(_ten())
    await db_session.commit()
    server = server_of(announced)
    await _run(db_session, server, apply=True)
    assert {(name, series_id) for _, name, series_id in (await history(db_session)).values()} == {(TRANSLATED, "new")}
    # Asked for, as when the libraries are read.
    assert all("LocationType" in call.kwargs["params"]["Fields"] for call in server.get.await_args_list if "/Episodes" in call.args[0])


async def test_they_follow_the_name_put_right_since_as_well(db_session):
    await next_pass(db_session, _today(FOLDER), plays=_ten())
    assert await _names(db_session) == {FOLDER}
    for name in (FOLDER.replace(".", " "), TRANSLATED):
        await next_pass(db_session, _today(name))
        assert await _names(db_session) == {name}


async def test_those_of_another_series_under_the_same_name_do_not_follow(db_session):
    """Two folders of one name: the plays of the second say nothing of their series either, and no relink named them."""
    await next_pass(db_session, _today(FOLDER), plays=_ten())
    await next_pass(db_session, _today(), plays=plays_of("else", (1, 2), name=FOLDER, title=_paper))
    assert await _names(db_session, "else") == {FOLDER}
    assert await _names(db_session, "lost") == {TRANSLATED}


async def test_the_part_of_a_series_that_another_holds_does_not_take_the_rest_along(db_session):
    """Gone for good, twelve episodes watched: a short series was made of its first six."""
    plays = plays_of("old", range(1, 13), title=story, seconds=of_a_file)
    await shelve(db_session, mini := held("mini", range(1, 7), name="Test Series: Origins", title=histoire, seconds=of_a_file))
    await read(db_session)
    assert (await relink(db_session, plays, mini))["paired"] == 6
    assert {name for item, name, _ in (await history(db_session)).values() if item.startswith("old")} == {"Test Series"}
