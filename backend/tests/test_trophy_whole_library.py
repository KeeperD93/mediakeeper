"""The trophy for a whole library, on what the libraries hold: given for good, so never while one is moving."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache, PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.achievements import (
    check_all_achievements,
    get_achievements_for_profile,
    seed_achievements,
)
from services.portal.trophy_rules import RULES, load_player
from services.portal.trophy_rules._player import Title
from services.settings import set_setting
from tests._library_inventory_helpers import HOUR, START, MediaServer, film, read
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_inventory_helpers import (
    NOW,
    SECOND,
    a_library,
    a_season,
    as_known_for_long,
    before,
    held_episode,
    held_film,
    seen,
)

TROPHY = "secret_total"
DAY = timedelta(days=1)
FILMS = [held_film(n) for n in range(100)]
SHOWS = [title for season in range(1, 101) for title in a_season(*range(1, 11), season=season)]


def _given(titles, watched, whole=("films",), **fields) -> bool | None:
    """Whether the rule gives it, ``None`` when it says nothing."""
    progress = RULES[TROPHY].read(before(titles, [seen(title) for title in watched], whole=whole, **fields))
    return None if progress is None else list(progress.steps) == [None]


@pytest.mark.parametrize(("titles", "library"), [(FILMS, "films"), (SHOWS, "shows")])
def test_every_title_of_a_large_library(titles, library):
    assert _given(titles, titles, whole=(library,)) is True
    assert _given(titles, titles[1:], whole=(library,)) is None
    # Too small, however well watched.
    assert _given(titles[1:], titles, whole=(library,)) is None
    # Seen to the last title, but not one that can be judged.
    assert _given(titles, titles, whole=()) is None


def test_films_and_episodes_of_a_mixed_library_are_both_asked_for():
    mixed = [*FILMS, *a_season(1, 2, library_id="films")]
    assert _given(mixed, mixed) is True
    assert _given(mixed, FILMS) is None
    assert _given([*FILMS, *a_season(1, season=0, library_id="films")], FILMS) is True  # But no special.


def test_a_series_never_opened_is_asked_for_beside_one_of_its_name():
    """Neither has a number: « Ghosts » is British, and American."""
    british = a_season(1, 2, 3, series="Ghosts")
    american = [
        held_episode(n, series="Ghosts", series_id="us", item_id=f"us-{n}", name=f"American story {n}", runtime_ticks=n * SECOND)
        for n in (1, 2, 3)
    ]
    assert _given([*SHOWS, *british, *american], [*SHOWS, *british], whole=("shows",)) is None
    assert _given([*SHOWS, *british, *american], [*SHOWS, *british, *american], whole=("shows",)) is True


def test_a_title_just_gone_is_asked_for_and_makes_no_library_larger():
    gone = held_film(200, missed_readings=48)
    assert _given([*FILMS, gone], FILMS) is None
    assert _given([*FILMS, gone], [*FILMS, gone]) is True
    assert _given([*FILMS[1:], gone], [*FILMS, gone]) is None


def test_two_copies_are_one_film():
    assert _given([*FILMS, held_film(0, item_id="4k", name="Le film", runtime_ticks=SECOND)], FILMS) is True
    assert _given([*FILMS[1:], held_film(1, item_id="4k")], FILMS) is None  # Ninety-nine of them.


def test_copies_that_nobody_numbered_make_no_library_larger():
    """Seen, both of them: nothing says that the second is another film."""
    copies = [held_film(0, item_id=item_id, tmdb_id=None) for item_id in ("hd", "4k")]
    assert _given([*FILMS[1:], *copies], [*FILMS[1:], *copies]) is True
    assert _given([*FILMS[2:], *copies], [*FILMS[2:], *copies]) is None  # Ninety-nine of them.
    # Of a film that has its number.
    copy = held_film(1, item_id="4k", tmdb_id=None)
    assert _given([*FILMS[1:], copy], [*FILMS[1:], copy]) is None


ONE = held_film(0)
UNNUMBERED = held_film(0, tmdb_id=None)
NAMELESS = held_film(0, tmdb_id=None, name="")


@pytest.mark.parametrize(("played", "now", "same"), [
    pytest.param(ONE, held_film(0, name="Renamed"), True, id="renamed"),
    pytest.param(ONE, held_film(0, item_id="new", tmdb_id=None), True, id="made again, not identified yet"),
    pytest.param(ONE, held_film(0, runtime_ticks=SECOND), True, id="another cut under the same id"),
    pytest.param(ONE, held_film(0, item_id="new", runtime_ticks=SECOND), False, id="a remake, maybe"),
    pytest.param(ONE, held_film(0, name="Another", runtime_ticks=SECOND, tmdb_id=1), False, id="its id given to another film"),
    pytest.param(UNNUMBERED, UNNUMBERED, True, id="nobody identified it"),
    pytest.param(UNNUMBERED, held_film(0, tmdb_id=None, runtime_ticks=SECOND), True, id="nor its better copy"),
    pytest.param(NAMELESS, held_film(0, name="", tmdb_id=None, runtime_ticks=SECOND), False, id="nor named it"),
])
def test_a_film_is_told_by_two_clues(played, now, same):
    assert _given([*FILMS[1:], now], [*FILMS[1:], played]) is (True if same else None)


def test_an_id_dealt_to_another_film_proves_nothing_of_it():
    """A library read since the server was installed again, beside one it still refuses."""
    other = held_film(0, name="Another", runtime_ticks=SECOND, tmdb_id=1)
    before_ = held_film(0, library_id="4k")
    assert _given([*FILMS[1:], other, before_], [*FILMS[1:], before_]) is None


def test_the_index_knows_the_number_of_a_film_that_left():
    """Watched from another library, under an id no title bears any more."""
    copy = held_film(0, item_id="4k", runtime_ticks=SECOND)
    for title, same in (
        (Title(None, None, None, None, removed=True, name="Test Movie 0", tmdb_id=9000), True),
        (Title(None, None, None, None, removed=True, name="Another", tmdb_id=9000), None),  # Of whom that id was once.
        (Title(None, None, None, None, removed=True, name="Test Movie 0", tmdb_id=9000, is_series=True), None),
    ):
        player = before(FILMS, [seen(film) for film in [*FILMS[1:], copy]], whole=("films",))
        object.__setattr__(player, "titles", {"4k": title})
        assert bool(RULES[TROPHY].read(player)) is bool(same)


@pytest.mark.parametrize(("fields", "judged"), [
    ({}, True), ({"quiet_readings": 6}, True), ({"quiet_readings": 5}, False), ({"complete_readings": 167}, False),
    ({"listed_at": NOW - 25 * HOUR}, False), ({"listed_at": NOW + 60 * DAY}, False), ({"listed_at": None}, False),
])
def test_a_library_is_judged_once_nothing_is_on_its_way_in(fields, judged):
    assert a_library(**fields).is_all_there(NOW) is judged


@pytest.fixture
async def alice(db_session) -> int:
    await seed_achievements(db_session)
    user, _ = await make_portal_user(db_session, username="alice")
    return user.id


async def _watches(db, items: list[dict], start: datetime = START - 200 * DAY) -> None:
    db.add_all(PlaybackSession(
        session_key=f"play-{item['Id']}", user_id="emby-alice", user_name="alice", item_id=item["Id"], item_name=item["Name"],
        item_type="Movie", duration_ticks=item["RunTimeTicks"], started_at=start + n * HOUR, last_seen_at=start + n * HOUR,
        ended_at=start + n * HOUR, completed_at=start + n * HOUR, is_active=False,
    ) for n, item in enumerate(items))
    await db.commit()


async def _seen_whole(db, user_id: int, at: datetime) -> bool:
    """Half an hour after the reading before ``at``."""
    db.expire_all()
    return RULES[TROPHY].read(await load_player(db, user_id, [TROPHY], now=at - HOUR / 2)) is not None


async def test_the_trophy_is_unlocked_by_the_last_title_and_kept(db_session, alice):
    films = [film(n) for n in range(120)]
    now = datetime.now(UTC)
    await read(db_session, MediaServer(films=films, series=[]), now)
    await as_known_for_long(db_session)

    async def unlocked() -> bool:
        return TROPHY in {unlock["achievement_id"] for unlock in await check_all_achievements(db_session, alice)}

    await _watches(db_session, films[:-1])
    assert not await unlocked()
    shown = {item["id"]: item for item in (await get_achievements_for_profile(db_session, alice))["items"]}
    assert TROPHY in shown and not shown[TROPHY]["required"]

    await _watches(db_session, films[-1:], now - DAY)
    assert await unlocked()

    # A film arrives: what is earned stays.
    await read(db_session, MediaServer(films=[*films, film(500)], series=[]), now + HOUR)
    assert not await unlocked()
    assert await db_session.scalar(select(UserAchievement.unlocked).where(UserAchievement.achievement_id == TROPHY))


@pytest.mark.parametrize("unseen", [0, 57, 119])
async def test_one_title_never_watched_is_enough_wherever_it_stands(db_session, alice, unseen):
    films = [film(n) for n in range(120)]
    at = await read(db_session, MediaServer(films=films))
    await as_known_for_long(db_session)
    await _watches(db_session, [item for item in films if item["Id"] != f"f{unseen}"])
    assert not await _seen_whole(db_session, alice, at)


async def test_a_title_left_out_of_the_statistics_is_not_asked_for(db_session, alice):
    films = [film(n) for n in range(120)]
    at = await read(db_session, MediaServer(films=films))
    await as_known_for_long(db_session)
    await _watches(db_session, films[:-1])
    assert not await _seen_whole(db_session, alice, at)
    await set_setting(db_session, "stats.exclusions", '[{"mode": "exact", "value": "Test Movie 119"}]')
    assert await _seen_whole(db_session, alice, at)


async def test_a_library_is_only_read_whole_when_a_few_of_its_titles_were_all_seen(db_session, alice):
    """Most members never see one whole: a check costs them a title in a hundred."""
    films = [film(n) for n in range(300)]
    at = await read(db_session, MediaServer(films=films))
    await as_known_for_long(db_session)
    sampled = set(await db_session.scalars(select(LibraryTitle.item_id).where(LibraryTitle.id % 101 == 0)))
    assert 2 <= len(sampled) <= 3

    async def loaded() -> int:
        return len((await load_player(db_session, alice, [TROPHY], now=at - HOUR / 2)).inventory.titles)

    await _watches(db_session, [item for item in films if item["Id"] not in sampled])
    assert await loaded() == 0
    await _watches(db_session, [item for item in films if item["Id"] in sampled])
    assert await loaded() == 300


async def test_a_library_that_fills_up_is_not_judged(db_session, alice):
    """A disk back after eight days, or a folder moved there: the media server takes hours to read it, and
    what it has read so far she has watched."""
    films = [film(n) for n in range(130)]
    server = MediaServer(films=films[:110])
    at = await read(db_session, server)
    await as_known_for_long(db_session)
    await _watches(db_session, films[:-1])
    assert await _seen_whole(db_session, alice, at)

    for count in (116, 122, 129):
        server.titles["films"] = films[:count]
        at = await read(db_session, server, at)
        assert not await _seen_whole(db_session, alice, at)
    at = await read(db_session, server, at, times=5)  # The last one comes five hours after the others.
    assert not await _seen_whole(db_session, alice, at)
    server.titles["films"] = films
    at = await read(db_session, server, at, times=9)
    assert not await _seen_whole(db_session, alice, at)

    await _watches(db_session, films[-1:], at - HOUR)
    assert await _seen_whole(db_session, alice, at)


async def test_a_server_installed_again_gives_nobody_what_another_library_was(db_session, alice):
    """Its ids go round: those of the films she has all seen are now those of a library she never opened."""
    mine, other = [film(n) for n in range(120)], [film(500 + n) for n in range(120)]
    server = MediaServer(films=mine, films_new=other)
    server.names = {"films": "Films", "films_new": "Archives"}
    at = await read(db_session, server)
    await as_known_for_long(db_session)
    await _watches(db_session, mine[:-1])

    def under_the_ids_of(items: list[dict], others: list[dict]) -> list[dict]:
        return [{**item, "Id": old["Id"]} for item, old in zip(items, others, strict=True)]

    server.titles = {"films": under_the_ids_of(other, mine), "films_new": under_the_ids_of(mine, other)}
    server.names = {"films": "Archives", "films_new": "Films"}
    at = await read(db_session, server, at)
    for _ in range(2):  # New to it, then as if read every hour for a week.
        assert not await _seen_whole(db_session, alice, at)
        await as_known_for_long(db_session)
    await db_session.execute(update(LibraryTitle).values(missed_readings=0).where(LibraryTitle.item_id.is_not(None)))
    assert not await _seen_whole(db_session, alice, at)


async def test_a_film_numbered_in_both_libraries_is_seen_in_each(db_session, alice):
    """She watched the other copy, that lasts longer: only the number says so."""
    films = [film(n) for n in range(120)]
    long_cut = film(900, Name="Le film", RunTimeTicks=9000 * SECOND)
    db_session.add_all(
        EmbyTmdbIndex(emby_item_id=item["Id"], tmdb_id=77, media_type="movie", title=item["Name"]) for item in (films[5], long_cut)
    )
    await db_session.commit()
    at = await read(db_session, MediaServer(films=films, films_uhd=[long_cut]))
    await as_known_for_long(db_session)
    await _watches(db_session, [*films[:5], *films[6:], long_cut])
    assert await _seen_whole(db_session, alice, at)
    assert await db_session.scalar(select(LibraryCache.count_movies).where(LibraryCache.lib_id == "films")) == 120
