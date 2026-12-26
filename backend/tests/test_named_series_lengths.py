"""An imported episode of a series found again lasts what TMDB says, or longer when the history says so."""
import pytest
from sqlalchemy import select

from constants.playback import TICKS_PER_SECOND
from models.playback_stats import PlaybackSession
from services.portal.emby_index import ask_about_all_watched
from services.portal.named_series import Found, unlink_all
from services.portal.named_series._lengths import lengths_of
from services.portal.trophy_rules import RULES, load_player
from tests._named_series_helpers import (  # noqa: F401 -- fixtures among them
    SEA,
    WOOD,
    a_recalculation_awaited,
    as_group,
    as_sessions,
    tmdb_of_series,
    watch,
)
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.usefixtures("a_recalculation_awaited")
MINUTE = 60 * TICKS_PER_SECOND


def _imported(who: str, *minutes: int, days_ago: int = 300, **fields) -> list[PlaybackSession]:
    """The ten episodes, played so long each, or as long as the last one said."""
    lasted = [*minutes, *minutes[-1:] * len(SEA)]
    plays = as_sessions(watch(who, SEA, item_id="its series", days_ago=days_ago), **fields)
    for play, played in zip(plays, lasted, strict=False):
        play.watched_seconds = play.exclusive_seconds = played * 60
    return plays


async def _counted(db, *plays: PlaybackSession) -> dict[str, int]:
    """Whether each has finished the series, once found."""
    ids = {who: (await make_portal_user(db, username=who))[0].id for who in dict.fromkeys(play.user_name for play in plays)}
    db.add_all(plays)
    await db.commit()
    await ask_about_all_watched(db)
    return {who: RULES["series_completed"].read(await load_player(db, user_id, ["series_completed"])).value for who, user_id in ids.items()}


async def _lengths(db, who: str = "alice") -> list[int | None]:
    """In minutes, episode after episode."""
    lengths = await db.scalars(
        select(PlaybackSession.runtime_ticks).where(PlaybackSession.user_name == who).order_by(PlaybackSession.episode_number, PlaybackSession.id)
    )
    return [length and length / MINUTE for length in lengths]


async def test_an_import_counts_once_its_episodes_have_a_length(db_session, tmdb_of_series):
    """To the minute. Every screen still tells an imported play by its empty duration."""
    tmdb_of_series.add(7, "Test Series", SEA, minutes=42)
    assert await _counted(db_session, *_imported("alice", 41), *_imported("bob", 41, 12, 41)) == {"alice": 1, "bob": 0}
    assert await _lengths(db_session) == [42] * 10
    assert set(await db_session.scalars(select(PlaybackSession.duration_ticks))) == {0}


async def test_an_end_of_two_hours_is_no_player_left_open(db_session, tmdb_of_series):
    """TMDB gives it the length of any other episode. Alice stopped after that much of it."""
    tmdb_of_series.add(7, "Test Series", SEA, minutes=25)
    counted = await _counted(db_session, *_imported("alice", 25), *_imported("bob", *[25] * 9, 120, days_ago=250))
    assert counted == {"alice": 0, "bob": 1}
    assert (await _lengths(db_session))[-1] == 120


async def test_a_file_lasts_at_least_what_anybody_played_of_it(db_session, tmdb_of_series):
    """A double end: TMDB gives the length of any other. Alice stopped half way, Bob saw it all."""
    tmdb_of_series.add(7, "Test Series", SEA, minutes=42)
    alice, bob = _imported("alice", 42), _imported("bob", *[42] * 9, 84, days_ago=200)
    assert await _counted(db_session, *alice, *bob) == {"alice": 0, "bob": 1}
    assert await _lengths(db_session) == [*[42] * 9, 84]


@pytest.mark.parametrize("read_from", ["duration_ticks", "runtime_ticks"])
async def test_what_the_media_server_said_of_a_file_is_known_too(db_session, tmdb_of_series, read_from):
    """Bob left the end at once: its length was read all the same, when he watched it here or once it was imported. However
    many stopped half way through it."""
    tmdb_of_series.add(7, "Test Series", SEA, minutes=42)
    said = as_sessions(watch("bob", SEA[9:], first=10), **{read_from: 84 * MINUTE}, watched_seconds=60, completed_at=None)
    counted = await _counted(db_session, *_imported("alice", 42), *_imported("carol", 42, days_ago=250), *said)
    assert (counted["alice"], counted["carol"]) == (0, 0)


async def test_a_scene_seen_twice_makes_no_file_longer(db_session, tmdb_of_series):
    """Bob watched here a file of 45 minutes for 55."""
    tmdb_of_series.add(7, "Test Series", SEA, minutes=45)
    assert await _counted(db_session, *_imported("alice", 45), *as_sessions(watch("bob", SEA, days_ago=200), watched_seconds=55 * 60)) == {"alice": 1, "bob": 1}
    assert await _lengths(db_session) == [45] * 10


@pytest.mark.parametrize("times", [1, 3], ids=["once", "each time he saw it"])
@pytest.mark.parametrize("minutes", [55, 24 * 60], ids=["a pause counted", "left open for a night"])
async def test_a_player_left_open_makes_no_file_longer(db_session, tmdb_of_series, minutes, times):
    """By Bob alone: half of those who saw it to its end have to have played as long."""
    tmdb_of_series.add(7, "Test Series", SEA, minutes=45)
    bob = [play for n in range(times) for play in _imported("bob", *[45] * 9, minutes, days_ago=200 - n)]
    assert await _counted(db_session, *_imported("alice", 45), *_imported("carol", 45, days_ago=250), *bob) == {"alice": 1, "carol": 1, "bob": 1}
    assert await _lengths(db_session) == [45] * 10


@pytest.mark.parametrize(("minutes", "finished"), [(55, 0), (24 * 60, 1)], ids=["a pause counted", "left open for a night"])
async def test_of_two_members_the_one_who_played_longer_is_believed(db_session, tmdb_of_series, minutes, finished):
    """Nobody can tell a pause from a double end. But no file lasts a day."""
    tmdb_of_series.add(7, "Test Series", SEA, minutes=45)
    assert await _counted(db_session, *_imported("alice", 45), *_imported("bob", *[45] * 9, minutes, days_ago=200)) == {"alice": finished, "bob": 1}


async def test_who_left_early_does_not_say_how_long_a_file_lasts(db_session, tmdb_of_series):
    """A double end that Bob saw whole and Alice half. Two others left it after ten minutes."""
    tmdb_of_series.add(7, "Test Series", SEA, minutes=42)
    early = [play for n, who in enumerate(("carol", "dave")) for play in _imported(who, *[42] * 9, 10, days_ago=250 - n)]
    counted = await _counted(db_session, *_imported("alice", 42), *_imported("bob", *[42] * 9, 84, days_ago=200), *early)
    assert counted == {"alice": 0, "bob": 1, "carol": 0, "dave": 0}


async def test_a_shorter_file_makes_no_episode_shorter(db_session, tmdb_of_series):
    """The one Bob watched here is cut, and Alice stopped where it ends."""
    tmdb_of_series.add(7, "Test Series", SEA, minutes=42)
    cut = as_sessions(watch("bob", SEA, days_ago=200), duration_ticks=25 * MINUTE, watched_seconds=25 * 60)
    assert (await _counted(db_session, *_imported("alice", 25), *cut))["alice"] == 0


async def test_a_length_tmdb_gave_before_is_not_that_of_the_file(db_session, tmdb_of_series):
    """Alice was given it alone. The history of Bob says that the end is a double one."""
    tmdb_of_series.add(7, "Test Series", SEA, minutes=42)
    await _counted(db_session, *_imported("alice", 42))
    await _counted(db_session, *_imported("bob", *[42] * 9, 84, days_ago=200))
    assert await _lengths(db_session, "bob") == [*[42] * 9, 84]


async def test_a_namesake_says_nothing_of_how_long_its_episodes_last(db_session, tmdb_of_series):
    tmdb_of_series.add(7, "Test Series", SEA, minutes=30)
    tmdb_of_series.add(8, "Test Series", WOOD, minutes=60)
    theirs = _imported("bob", 60, days_ago=200)
    for play, title in zip(theirs, WOOD, strict=True):
        play.item_name = title
    assert await _counted(db_session, *_imported("alice", 30), *theirs) == {"alice": 1, "bob": 1}
    assert (await _lengths(db_session), await _lengths(db_session, "bob")) == ([30] * 10, [60] * 10)


async def test_one_tmdb_has_no_length_for_takes_the_longest_of_its_season(db_session, tmdb_of_series):
    """So does one it does not list."""
    tmdb_of_series.add(7, "Test Series", SEA)
    for episode, minutes in zip(tmdb_of_series.series[7]["seasons"][0], (42, 50, 0, 42, None), strict=False):
        episode["minutes"] = minutes
    more = as_sessions(watch("alice", ["The Epilogue"], first=11, item_id="its series"))
    await _counted(db_session, *_imported("alice", 40), *more)
    assert await _lengths(db_session) == [42, 50, 50, 42, 50, *[45] * 5, 50]


@pytest.mark.parametrize("why_not", ["TMDB has none", "it was not played at all", "the media server said it", "it was watched here"])
async def test_no_length_is_made_up(db_session, tmdb_of_series, why_not):
    tmdb_of_series.add(7, "Test Series", SEA, minutes=0 if why_not == "TMDB has none" else 42)
    plays = _imported("alice", 0 if why_not == "it was not played at all" else 41)
    if why_not == "the media server said it":
        for play in plays:
            play.runtime_ticks = 60 * MINUTE
    elif why_not == "it was watched here":
        plays = as_sessions(watch("alice", SEA))
    await _counted(db_session, *plays)
    assert await _lengths(db_session) == [60 if why_not == "the media server said it" else None] * 10


def test_only_the_plays_found_are_given_one():
    group = as_group(watch("alice", SEA[:3]), with_series=[1])
    group.plays = [play._replace(without_length=True) for play in group.plays]
    minutes = {(1, n): 42 for n in range(1, 4)}
    assert lengths_of(group, Found(7, {}, group.without_series, minutes, {0, 1, 2})) == {0: 42 * MINUTE, 2: 42 * MINUTE}


async def test_the_lengths_go_with_the_links(db_session, tmdb_of_series):
    tmdb_of_series.add(7, "Test Series", SEA, minutes=42)
    assert await _counted(db_session, *_imported("alice", 42)) == {"alice": 1}
    await unlink_all(db_session)
    assert await _lengths(db_session) == [None] * 10
