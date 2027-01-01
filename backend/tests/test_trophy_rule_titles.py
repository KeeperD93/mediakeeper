"""What a title is, for the trophies that ask: its year, its languages, its genres, its library, its saga."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from constants.libraries import SETTLED_READINGS
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache, PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.trophy_rules import RULES, Play, load_player
from services.portal.trophy_rules._player import Title
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_rule_helpers import a_play, player_of, value_of

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
FILM = Title(2001, "fr", NOON - 400 * DAY, None, removed=False, name="Test Movie")
SHOW = FILM._replace(name="Test Show", is_series=True)
MUSEUM = {"lib-1": "movies"}


def _films(count: int, **fields) -> list[Play]:
    return [a_play(NOON + HOUR * n / 10, **{"item_id": f"item-{n}", **fields}) for n in range(count)]


def _episode(at: datetime = NOON, **fields) -> Play:
    return a_play(at, **{
        "item_id": "episode-1", "item_type": "Episode", "series_name": "Test Show", "series_id": "show-1", **fields,
    })


def _titles(plays: list[Play], **fields) -> dict[str, Title]:
    return {play.item_id: FILM._replace(**fields) for play in plays}


@pytest.mark.parametrize(("key", "plays", "facts"), [
    ("audio_languages", _films(1, audio_language="fre"), {}),
    ("subtitle_languages", _films(1, subtitle_language="fre"), {}),
    ("original_languages", _films(1), {}),
    ("genre_diversity", _films(1, genres="Drama"), {}),
    ("genre_master", _films(100, genres="Drama"), {}),
    ("secret_butterfly", _films(1, genres="Drama,Comedy,Crime,War,Sport"), {}),
    ("library_explorer", _films(1), {}),
    ("secret_4k", _films(1, resolution="4K"), {}),
    ("secret_purist", _films(1, audio_language="fre"), {}),
    ("secret_classic", _films(1), {"production_year": 1979}),
    ("decades_watched", _films(1), {}),
    ("secret_late", _films(1), {}),
    ("secret_triple", _films(3), {"collection_id": 7}),
])
def test_a_title_counts_once_it_is_watched_to_the_end(key, plays, facts):
    known = {"titles": _titles(plays, **facts), "libraries": MUSEUM}
    assert value_of(key, plays, **known) == 1
    assert value_of(key, [*plays[:-1], plays[-1]._replace(completed_at=None)], **known) == 0
    late = plays[-1].started_at + 3 * HOUR
    progress = RULES[key].read(player_of([*plays[:-1], plays[-1]._replace(completed_at=late)], **known))
    assert progress.steps[0] == (None if key == "library_explorer" else late)


def test_seven_years_of_one_decade_are_one_decade():
    films = _films(7)
    titles = {film.item_id: FILM._replace(production_year=2001 + n) for n, film in enumerate(films)}
    assert value_of("decades_watched", films, titles=titles) == 1
    assert value_of("decades_watched", films, titles={**titles, "item-0": FILM._replace(production_year=1999)}) == 2


def test_a_film_of_1980_is_no_classic():
    films = _films(1)
    assert value_of("secret_classic", films, titles=_titles(films, production_year=1980)) == 0


@pytest.mark.parametrize("fields", [{}, {"session_key": "js_1", "item_id": "show-1", "series_id": None}])
def test_an_episode_is_what_its_series_is(fields):
    """Whether the play knows its series, or an import bears the id of the series for its own."""
    episode, titles = _episode(audio_language="fre", **fields), {"show-1": SHOW._replace(production_year=1965)}
    for key in ("decades_watched", "secret_purist", "secret_late", "original_languages"):
        assert value_of(key, [episode], titles=titles) == 1, key
        assert value_of(key, [episode], titles={"episode-1": FILM, "show-1": FILM}) == 0, key  # a film took the id
    # Its text names a movie.
    assert value_of("secret_classic", [episode], titles=titles) == 0


@pytest.mark.parametrize("played", [{}, {"item_type": "Episode", "series_name": "Test Show", "series_id": "item-0"}])
def test_a_title_gone_from_the_library_still_counts_under_its_name(played):
    """A server installed again gives the same id to another title: that one says nothing of this play."""
    plays = _films(2, audio_language="fre", **played)
    known = SHOW if played else FILM
    gone = known._replace(removed=True)

    def dates(key: str, title: Title) -> list:
        titles = {"item-0": title, "item-1": known._replace(production_year=1990)}
        return list(RULES[key].read(player_of(plays, titles=titles)).steps)

    if played:
        plays[1] = plays[1]._replace(series_id="item-1")
    first, second = (play.completed_at for play in plays)
    assert dates("decades_watched", gone) == [first, second]
    assert dates("decades_watched", gone._replace(name="Another Title")) == [None]
    assert dates("secret_purist", gone) == [first, second]
    assert dates("decades_watched", gone._replace(name=(known.name or "").upper())) == [first, second]


def test_a_language_is_one_however_it_is_spelled():
    spellings = ("fre", "fra", "FRE", "fre-FR", "fr", "eng", "en-US")
    films = [film._replace(audio_language=code, subtitle_language=code) for film, code in zip(_films(7), spellings, strict=True)]
    assert [value_of(key, films) for key in ("audio_languages", "subtitle_languages")] == [2, 2]
    silent = [film._replace(audio_language=code) for film, code in zip(_films(5), (None, "", "und", "zxx", "mul"), strict=True)]
    assert value_of("audio_languages", silent) == 0
    assert value_of("original_languages", _films(1), titles=_titles(_films(1), original_language="xx")) == 0


@pytest.mark.parametrize(("audio", "original"), [("fra", "fr"), ("dan", "da"), ("nob", "no"), ("nor", "nb"), ("nno", "nn"), ("ell", "el")])
def test_the_original_language_is_recognised_in_either_code(audio, original):
    films = _films(1, audio_language=audio)
    assert value_of("secret_purist", films, titles=_titles(films, original_language=original)) == 1
    assert value_of("secret_purist", films, titles=_titles(films, original_language="ja")) == 0


@pytest.mark.parametrize("key", ["secret_4k", "secret_purist"])
def test_the_same_title_again_is_no_other_title(key):
    films = [a_play(NOON + DAY * n, resolution="4K", audio_language="fre") for n in range(3)]
    assert value_of(key, films, titles={"item-1": FILM}) == 1


def test_a_genre_is_mastered_by_a_hundred_different_titles():
    again = [a_play(NOON + HOUR * n, genres="Drama") for n in range(100)]
    assert value_of("genre_master", again) == 0
    assert value_of("genre_master", _films(100, genres="Drama,Comedy")) == 2
    assert value_of("genre_master", _films(100, genres="Drama,Drama")) == 1


@pytest.mark.parametrize(("one", "other"), [
    ("Comedy,Drama,Action", "Comédie,Drame,Action"),
    ("Familial,Crime,Horreur", "famille, POLICIER ,Horror"),
    # Some of the series.
    ("Sci-Fi & Fantasy,Mystery,Kids", "Science-Fiction & Fantastique,Mystère,Kids"),
    # TMDB has none of these: under one name whatever its case.
    ("Anime,Sport,Food", "anime,SPORT,food"),
])
def test_a_genre_is_one_whatever_language_names_it(one, other):
    """The series can bear those of another service, and a media server can change its language."""
    films = [film._replace(genres=genres) for film, genres in zip(_films(100), [one, other] * 50, strict=True)]
    assert value_of("genre_diversity", films) == 3
    assert value_of("secret_butterfly", films) == 0
    assert value_of("genre_master", films) == 3
    assert value_of("genre_master", films[1:]) == 0
    assert value_of("secret_butterfly", [*films, a_play(NOON, item_id="more", genres="Western,War")]) == 1


def test_only_a_film_makes_somebody_bilingual():
    twice = [a_play(NOON + DAY * n, audio_language=code) for n, code in enumerate(("fre", "eng"))]
    assert value_of("secret_bilingual", twice) == 1
    assert value_of("secret_bilingual", [twice[0], twice[1]._replace(audio_language="fra")]) == 0
    assert value_of("secret_bilingual", [play._replace(item_type="Episode") for play in twice]) == 0


def test_a_play_from_before_its_file_was_kept_says_nothing_of_the_language_heard():
    """The first track of the file, and it was the other one: only what was recorded since makes two languages."""
    before = a_play(NOON, audio_language="fre", file_name=None)
    after = [a_play(NOON + DAY * n, audio_language=code) for n, code in enumerate(("eng", "eng", "fre"), start=1)]
    assert value_of("secret_bilingual", [before, *after[:2]]) == 0
    bilingual = RULES["secret_bilingual"].read(player_of([before, *after]))
    assert (bilingual.value, bilingual.reached(1)) == (1, NOON + 3 * DAY)


def test_a_trilogy_is_three_films_of_one_collection_in_a_day():
    films = _films(3)
    saga = _titles(films, collection_id=7)

    def read(plays: list[Play], **changed) -> list:
        return list(RULES["secret_triple"].read(player_of(plays, titles={**saga, **changed})).steps)

    assert read(films) == [films[2].completed_at]
    assert read(films, **{"item-1": FILM._replace(collection_id=8)}) == []
    assert read(films, **{"item-1": FILM}) == []  # part of none
    assert read([films[0], films[0], films[1]]) == []
    assert read([*films[:2], films[2]._replace(started_at=NOON + DAY, completed_at=NOON + DAY)]) == []
    # Nobody has asked TMDB about an earlier film yet: it may have been of a saga too.
    unasked = a_play(NOON - DAY, item_id="item-9")
    assert read([unasked, *films], **{"item-9": FILM._replace(asked=False)}) == [None]
    assert read([unasked, *films], **{"item-9": FILM}) == [films[2].completed_at]


def test_a_series_nobody_knows_only_troubles_the_dates_of_the_rules_that_count_episodes():
    plays = [_episode(NOON - DAY, series_id=None), *_films(1)]
    titles = {"item-0": FILM._replace(production_year=1960)}
    assert RULES["secret_classic"].read(player_of(plays, titles=titles)).steps == (NOON,)
    assert RULES["decades_watched"].read(player_of(plays, titles=titles)).steps == [None]


async def _library(db, number: int, name: str, kind: str | None, *, holds: str | None = None) -> None:
    """One read for seven days. ``holds``: the type of the title it has."""
    db.add(LibraryCache(
        lib_id=f"lib-{number}", name=name, collection_type=kind, complete_readings=SETTLED_READINGS, listed_at=NOON, updated_at=NOON,
    ))
    if holds:
        db.add(LibraryTitle(library_id=f"lib-{number}", item_id="1", item_type=holds, name="Test title", arrived_at=NOON))


def _finished(n: int, **fields) -> PlaybackSession:
    at = NOON + DAY * n
    return PlaybackSession(**{
        "session_key": f"play-{n}", "user_id": "emby-alice", "user_name": "alice", "item_id": f"item-{n}",
        "item_name": "Test Movie", "item_type": "Movie", "started_at": at, "last_seen_at": at + HOUR,
        "ended_at": at + HOUR, "completed_at": at + HOUR, "is_active": False, "file_name": "Test Movie.mkv", **fields,
    })


@pytest.mark.asyncio
async def test_explorer_asks_for_the_libraries_that_hold_films_or_series(db_session):
    """Neither the songs, nor the home videos, nor an empty library keep it out of reach."""
    alice, _ = await make_portal_user(db_session, username="alice")
    db_session.add_all([_finished(0, library_id="lib-1", library_name="Old name"), _finished(1, library_id="lib-2")])
    await db_session.commit()

    async def explored() -> int:
        await db_session.commit()
        return RULES["library_explorer"].read(await load_player(db_session, alice.id, ["library_explorer"])).value

    assert await explored() == 0  # no library known yet
    await _library(db_session, 1, "Films", "movies", holds="Movie")
    await _library(db_session, 2, "Test Shows", "tvshows", holds="Episode")
    await _library(db_session, 3, "Songs", "music")
    await _library(db_session, 4, "Holidays", "homevideos", holds="Movie")
    await _library(db_session, 5, "Coming soon", "movies")
    await _library(db_session, 6, "Test folder", "unknown")
    assert await explored() == 1
    await _library(db_session, 7, "Everything", "unknown", holds="Movie")
    assert await explored() == 0
    # Recorded before the id was kept, the name answers; an id still known does before any name.
    db_session.add(_finished(2, library_id="lib-1", library_name="Everything"))
    assert await explored() == 0
    db_session.add(_finished(3, library_name=" everything "))
    assert await explored() == 1


@pytest.mark.asyncio
async def test_a_language_counts_once_tmdb_has_answered(db_session):
    """Kept from a title that bore this number before, it would give a trophy for good."""
    alice, _ = await make_portal_user(db_session, username="alice")
    for n, language in enumerate(("fr", "en", "ko")):
        db_session.add_all([_finished(n, audio_language=language), EmbyTmdbIndex(
            emby_item_id=f"item-{n}", tmdb_id=n, media_type="movie", title="Test Movie", original_language=language,
            enriched_at=None if n == 2 else NOON,
        )])
    await db_session.commit()

    async def values() -> list[int]:
        keys = ("original_languages", "secret_purist")
        player = await load_player(db_session, alice.id, keys)
        return [RULES[key].read(player).value for key in keys]

    assert await values() == [2, 2]
    await db_session.execute(update(EmbyTmdbIndex).values(enriched_at=NOON))
    await db_session.commit()
    assert await values() == [3, 3]


@pytest.mark.asyncio
async def test_the_check_reads_the_series_and_what_left_the_library(db_session):
    """World Palette counts the languages works were made in, Globe-Trotter those heard."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    languages = ("fr", "en", "ja", "ko", "da")
    for n, language in enumerate(languages[:3]):
        db_session.add(_finished(n, audio_language="fre"))
        db_session.add(EmbyTmdbIndex(
            emby_item_id=f"item-{n}", tmdb_id=n, media_type="movie", title="Test Movie", production_year=1950 + 10 * n,
            original_language=language, enriched_at=NOON,
        ))
    episode = {"item_type": "Episode", "item_name": "Test Episode", "audio_language": "fre"}
    db_session.add_all([
        _finished(3, series_id="show-3", series_name="Test Show", **episode),
        _finished(4, series_id="show-4", series_name="Gone Show", **episode),
        EmbyTmdbIndex(
            emby_item_id="show-3", tmdb_id=3, media_type="tv", title="Test Show", production_year=1980,
            original_language=languages[3], enriched_at=NOON,
        ),
        RemovedTitle(
            emby_item_id="show-4", tmdb_id=4, media_type="tv", title="Gone Show", production_year=1990,
            original_language=languages[4], enriched_at=NOON,
        ),
    ])
    await db_session.commit()

    # Hers, his, and what TMDB has not been asked about yet: its language may be that of another title.
    db_session.add_all([_finished(5, audio_language="fre"), EmbyTmdbIndex(
        emby_item_id="item-5", tmdb_id=5, media_type="movie", title="Test Movie", original_language="fr",
    )])
    await db_session.commit()
    player = await load_player(db_session, alice.id, ["original_languages"])
    assert {item_id: (title.is_series, title.removed, title.asked) for item_id, title in player.titles.items()} == {
        **dict.fromkeys(("item-0", "item-1", "item-2"), (False, False, True)),
        "show-3": (True, False, True), "show-4": (True, True, True), "item-5": (False, False, False),
    }

    unlocked = {unlock["achievement_id"] for unlock in await check_all_achievements(db_session, alice.id)}

    assert {"world_palette_1", "time_traveler_2"} <= unlocked
    assert "globe_trotter_1" not in unlocked
