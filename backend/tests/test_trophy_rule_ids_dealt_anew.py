"""A media server installed again deals its ids anew: the title one designates now says nothing of whoever
played the title before. Its name tells them apart or, once renamed, its length to the second."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from models.library_title import LibraryTitle
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.achievements_seasonal import _compute_seasonal_years
from services.portal.profile_stats_viewing import compute_genre_stats
from services.portal.trophy_rules import RULES, Need, Play, Title, load_player
from services.portal.trophy_rules._others import OtherPlay, Others
from services.title_evidence import plain
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_inventory_helpers import SECOND, held_episode, held_film, shelve
from tests._trophy_rule_helpers import a_play, player_of

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
HOUR, DAY = timedelta(hours=1), timedelta(days=1)
LASTS = 6007 * SECOND
FILM = Title(1965, "fr", NOON - 400 * DAY, 7, removed=False, name="Test Movie", genre_ids=[27], christmas=True)
BOB = Others([OtherPlay("item-9", NOON - DAY, NOON - DAY)])
# Every rule that asks what a title is, and a day it answers to.
ASKING = {
    "secret_classic": NOON, "decades_watched": NOON, "original_languages": NOON, "secret_purist": NOON, "secret_late": NOON,
    "secret_triple": NOON, "secret_pilot": NOON, "secret_halloween": datetime(2025, 10, 31, 12, tzinfo=UTC),
    "secret_christmas": datetime(2025, 12, 25, 12, tzinfo=UTC),
}


def _earned(key: str, *, name: str | None = "Test Movie", lasts: int | None = None, played: int | None = LASTS) -> bool:
    """Whether the rule finds anything in three films, once their ids are those of titles of that name and length."""
    day = ASKING[key]
    films = [
        a_play(day + n * HOUR, item_id=f"item-{n}", audio_language="fre", length_ticks=played) for n in range(3)
    ]
    now = FILM._replace(name=name, date_created=day - DAY if key == "secret_pilot" else day - 400 * DAY)
    titles = {film.item_id: now._replace(lengths={film.item_id: lasts}) if lasts else now for film in films}
    return RULES[key].read(player_of(films, titles=titles, others=BOB)).value > 0


@pytest.mark.parametrize("key", ASKING)
def test_a_film_whose_id_went_to_another_earns_nothing_for_it(key):
    assert _earned(key)
    assert _earned(key, name="TEST - movie!")
    assert not _earned(key, name="Another Title")


def test_a_rule_that_asks_what_a_title_is_has_its_day_above():
    """The rules of whole series compare the episodes themselves, and the other festive genres are read as that of Halloween."""
    asking = {key for key, rule in RULES.items() if rule.title_field and Need.INVENTORY not in rule.needs}
    assert asking - set(ASKING) == {"secret_friday13", "secret_valentine", "secret_easter", "secret_summer"}


@pytest.mark.parametrize("key", ASKING)
def test_a_film_renamed_keeps_its_plays_by_its_length(key):
    """Its title was corrected, or is now read in another language."""
    assert _earned(key, name="Le film de test", lasts=LASTS)
    assert _earned(key, name="Le film de test", lasts=LASTS + SECOND)  # as the media server rounds it
    assert not _earned(key, name="Le film de test", lasts=LASTS + 2 * SECOND)
    assert not _earned(key, name="Le film de test", lasts=LASTS, played=None)


@pytest.mark.parametrize("nameless", [None, "", "???"])
def test_a_title_without_a_name_is_nobody_s(nameless):
    """Not even that of a play that has none either."""
    titles = {"item-1": FILM._replace(name=nameless), "show-1": FILM._replace(name=nameless, is_series=True)}
    for played in (None, "", "!!!"):
        film = a_play(NOON, item_name=played)
        episode = film._replace(item_type="Episode", item_id="episode-1", series_id="show-1", series_name=played)
        player = player_of([film, episode], titles=titles)
        assert [player.title_of(play) for play in player.plays] == [None, None]


def test_a_name_made_of_signs_is_still_a_name():
    assert player_of([], titles={"item-1": FILM._replace(name="$")}).title_of(a_play(NOON, item_name="$"))


def test_two_films_that_bore_one_id_are_not_one_heard_in_two_languages():
    french = a_play(NOON, audio_language="fre", length_ticks=LASTS)
    other = french._replace(started_at=NOON + DAY, completed_at=NOON + DAY, audio_language="eng", item_name="Another Title")

    def bilingual(*plays: Play) -> int:
        return RULES["secret_bilingual"].read(player_of(list(plays))).value

    assert bilingual(french, other._replace(length_ticks=LASTS // 2)) == 0
    assert bilingual(french, other._replace(length_ticks=None)) == 0
    assert bilingual(french, other) == 1  # renamed in between
    # A third play is compared with each of those before.
    assert bilingual(french, other._replace(length_ticks=LASTS // 2), a_play(NOON + 2 * DAY, audio_language="eng")) == 1


def _episode(**fields) -> Play:
    return a_play(NOON, **{
        "item_type": "Episode", "item_id": "episode-1", "series_id": "show-1", "series_name": "Test Show",
        "length_ticks": LASTS, **fields,
    })


def test_a_series_renamed_keeps_the_plays_of_the_episodes_it_still_holds():
    renamed = FILM._replace(name="La série de test", is_series=True, tmdb_id=88, lengths={"episode-1": LASTS, "episode-2": LASTS})
    player = player_of([], titles={"show-1": renamed})
    assert player.title_of(_episode()) == player.title_of(_episode(item_id="episode-2")) == renamed
    assert player.series_number(_episode()) == 88
    # Its file was replaced, it is there no more, or it is known by its series alone. The episodes of two
    # series often last the same to the second: only the same file lasts the same to the hundredth.
    for other in (_episode(length_ticks=LASTS // 2), _episode(length_ticks=LASTS + SECOND // 2), _episode(item_id="episode-3")):
        assert player.title_of(other) is None and player.series_number(other) is None
    assert player.title_of(_episode(session_key="js_1", item_id="show-1", series_id=None)) is None


def test_an_import_under_the_id_of_its_series_is_told_by_its_name():
    imported = _episode(session_key="js_1", item_id="show-1", series_id=None)
    show = FILM._replace(name="Test Show", is_series=True)
    assert player_of([], titles={"show-1": show}).title_of(imported) == show
    assert player_of([], titles={"show-1": show._replace(name="Another Show")}).title_of(imported) is None


def test_two_films_of_one_length_to_the_second_are_told_apart_by_nothing():
    """Accepted: films last minutes apart, and asking for the name alone would lose those renamed since."""
    assert _earned("secret_classic", name="Another Title", lasts=LASTS)


async def _watched(db, *, name: str = "Test Movie", started: datetime = NOON, **fields) -> int:
    alice, _ = await make_portal_user(db, username="alice")
    db.add(PlaybackSession(**{
        "session_key": "play-1", "user_id": "emby-alice", "user_name": "alice", "item_id": "film-1", "item_name": name,
        "item_type": "Movie", "started_at": started, "last_seen_at": started + HOUR, "ended_at": started + HOUR,
        "completed_at": started + HOUR, "is_active": False, "duration_ticks": LASTS, "position_ticks": LASTS, **fields,
    }))
    return alice.id


def _known(record: type, item_id: str, name: str | None, **fields) -> EmbyTmdbIndex | RemovedTitle:
    return record(**{
        "emby_item_id": item_id, "tmdb_id": 12345, "media_type": "movie", "title": name, "production_year": 1965,
        "original_language": "fr", "genre_ids": [27], "enriched_at": NOON, **fields,
    })


async def _decades(db, user_id: int) -> int:
    await db.commit()
    return RULES["decades_watched"].read(await load_player(db, user_id, ["decades_watched"])).value


@pytest.mark.asyncio
@pytest.mark.parametrize("record", [EmbyTmdbIndex, RemovedTitle])
@pytest.mark.parametrize(("known", "held", "lasts", "counts"), [
    ("Test Movie", None, None, 1),
    ("Le film de test", "Le film de test", LASTS, 1),
    ("Le film de test", "Le film de test", LASTS + 9 * SECOND, 0),
    ("Le film de test", None, None, 0),
    # The libraries are read every hour, the whole index every two and its newest titles every five minutes: the one
    # still holds the film she watched when the other already names the film that took its id, or the other way round.
    ("Another Title", "Test Movie", LASTS, 0),
    ("Another Title", "Le film de test", LASTS, 0),
])
async def test_the_libraries_only_say_how_long_the_title_of_the_index_lasts(db_session, record, known, held, lasts, counts):
    alice = await _watched(db_session)
    db_session.add(_known(record, "film-1", known))
    if held:
        await shelve(db_session, held_film(1, name=held, runtime_ticks=lasts))
    assert await _decades(db_session, alice) == counts


@pytest.mark.asyncio
@pytest.mark.parametrize(("number", "counts"), [(12345, 1), (99, 0), (None, 0)])
async def test_a_film_renamed_counts_before_the_libraries_are_read_again(db_session, number, counts):
    """The whole library changed language: the index names each film anew hours before the libraries do. Its
    number did not change, and every trophy about titles fell back to nothing meanwhile."""
    alice = await _watched(db_session)
    db_session.add(_known(EmbyTmdbIndex, "film-1", "Le film de test"))
    await shelve(db_session, held_film(1, name="Test Movie", runtime_ticks=LASTS, tmdb_id=number))
    await db_session.execute(update(PlaybackSession).values(item_name="Der Testfilm"))
    assert await _decades(db_session, alice) == counts


@pytest.mark.asyncio
@pytest.mark.parametrize(("known", "held", "lasts", "counts"), [
    ("Test Show", None, None, 1),
    ("La série de test", "La série de test", LASTS, 1),
    ("La série de test", "La série de test", LASTS // 2, 0),
    ("Another Show", "Test Show", LASTS, 0),
])
async def test_a_series_is_told_by_the_length_of_the_episode_played(db_session, known, held, lasts, counts):
    alice = await _watched(
        db_session, name="Pilot", item_type="Episode", item_id="episode-1", series_id="show-1", series_name="Test Show",
    )
    db_session.add(_known(EmbyTmdbIndex, "show-1", known, media_type="tv"))
    if held:
        await shelve(db_session, held_episode(
            1, item_id="episode-1", name="Pilot", series_id="show-1", series_key=plain(held), runtime_ticks=lasts,
        ))
    assert await _decades(db_session, alice) == counts


@pytest.mark.asyncio
@pytest.mark.parametrize("play", [
    {},
    # Imported: the media server said how long its title lasts.
    {"session_key": "js_1", "duration_ticks": 0, "runtime_ticks": LASTS, "watched_seconds": LASTS // SECOND, "completed_at": None},
], ids=["recorded here", "imported"])
@pytest.mark.parametrize(("known", "counts"), [("Le film de test", True), ("Another Title", False)])
async def test_the_year_badges_and_the_genres_of_the_profile_follow_the_trophies(db_session, known, counts, play):
    halloween = datetime(2025, 10, 31, 20, tzinfo=UTC)
    alice = await _watched(db_session, started=halloween, **play)
    db_session.add(_known(EmbyTmdbIndex, "film-1", known))
    await shelve(db_session, held_film(1, name=known, runtime_ticks=LASTS if counts else LASTS // 2))
    await db_session.commit()

    assert (await _compute_seasonal_years(db_session, alice))["secret_halloween"] == ([2025] if counts else [])
    genres = await compute_genre_stats(db_session, None, None, user_filter=PlaybackSession.user_id == "emby-alice")
    assert [genre["id"] for genre in genres] == ([27] if counts else [])


@pytest.mark.asyncio
async def test_a_title_the_media_server_renumbered_lends_its_length_to_nobody(db_session):
    """Its row stays for a week, without an id."""
    alice = await _watched(db_session)
    db_session.add(_known(EmbyTmdbIndex, "film-1", "Another Title"))
    await shelve(db_session, held_film(1, item_id=None, name="Another Title", runtime_ticks=LASTS))
    assert await _decades(db_session, alice) == 0
    assert (await db_session.get(LibraryTitle, 1)).item_id is None
