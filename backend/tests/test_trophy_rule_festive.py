"""The trophies of a festive day, whatever the language the media server describes its films in."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.achievements_seasonal import _compute_seasonal_years
from services.portal.emby_index import _enrich
from services.portal.trophy_rules import RULES, Title
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_rule_helpers import a_play, player_of, value_of

HOUR = timedelta(hours=1)
# Trophy -> a day it is earned on, the TMDB genres it takes, and one it does not.
FESTIVE = {
    "secret_halloween": (datetime(2025, 10, 31, 20, tzinfo=UTC), (27,), 53),
    "secret_friday13": (datetime(2026, 2, 13, 20, tzinfo=UTC), (27,), 53),
    "secret_valentine": (datetime(2026, 2, 14, 20, tzinfo=UTC), (10749,), 35),
    "secret_easter": (datetime(2026, 4, 5, 14, tzinfo=UTC), (10751,), 16),
    "secret_summer": (datetime(2025, 7, 14, 20, tzinfo=UTC), (12, 28), 35),
}
EARNED = [(key, genre) for key, (_, genres, _) in FESTIVE.items() for genre in genres]
# As three media servers name a genre, in German, in Spanish and in Japanese.
SPOKEN = ("Liebesfilm", "Terror", "ホラー")
CHRISTMAS_DAY = datetime(2025, 12, 25, 20, tzinfo=UTC)
CHRISTMAS = {"keywords": {"keywords": [{"id": 207317, "name": "christmas"}]}}


def _tmdb_says(monkeypatch, details: dict) -> None:
    answer = SimpleNamespace(status_code=200, json=lambda: details)
    monkeypatch.setattr(_enrich, "get_external_client", lambda: SimpleNamespace(get=AsyncMock(return_value=answer)))


def _played(started: datetime, genres: str | None, **fields) -> PlaybackSession:
    return PlaybackSession(**{
        "session_key": "play-1", "user_id": "emby-alice", "user_name": "alice", "item_id": "film-1", "item_name": "Test Movie",
        "item_type": "Movie", "genres": genres, "started_at": started, "ended_at": started + 2 * HOUR,
        "completed_at": started + 2 * HOUR, "is_active": False, **fields,
    })


async def _earned(db, user_id: int) -> set[str]:
    return {unlock["achievement_id"] for unlock in await check_all_achievements(db, user_id)}


@pytest.mark.asyncio
@pytest.mark.parametrize("record", [EmbyTmdbIndex, RemovedTitle])
@pytest.mark.parametrize(("key", "genre", "spoken"), [(*earned, spoken) for earned, spoken in zip(EARNED, SPOKEN * 2, strict=True)])
async def test_a_film_already_watched_counts_once_tmdb_says_its_genres(db_session, monkeypatch, key, genre, spoken, record):
    """Whatever the language of its names, in the library or gone since."""
    day = FESTIVE[key][0]
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    # Asked about by an earlier version, which kept nothing of the genres.
    db_session.add_all([_played(day, spoken), record(
        emby_item_id="film-1", tmdb_id=12345, media_type="movie", title="Test Movie", enriched_at=day,
    )])
    await db_session.commit()
    assert key not in await _earned(db_session, alice.id)

    _tmdb_says(monkeypatch, {"genres": [{"id": 18, "name": "Drama"}, {"id": genre, "name": "Any"}]})
    await _enrich.enrich_index(db_session, "key")

    assert key in await _earned(db_session, alice.id)
    assert (await _compute_seasonal_years(db_session, alice.id))[key] == [day.year]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["Fröhliche Weihnachten, Test", "Una Navidad de prueba", "テストのクリスマス", "Test Movie"])
async def test_a_christmas_film_counts_once_tmdb_says_so(db_session, monkeypatch, name):
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    db_session.add_all([_played(CHRISTMAS_DAY, None, item_name=name), EmbyTmdbIndex(
        emby_item_id="film-1", tmdb_id=12345, media_type="movie", title=name, enriched_at=CHRISTMAS_DAY,
    )])
    await db_session.commit()
    assert "secret_christmas" not in await _earned(db_session, alice.id)

    _tmdb_says(monkeypatch, CHRISTMAS)
    await _enrich.enrich_index(db_session, "key")

    assert "secret_christmas" in await _earned(db_session, alice.id)
    assert (await _compute_seasonal_years(db_session, alice.id))["secret_christmas"] == [2025]


@pytest.mark.parametrize("spoken", [None, *SPOKEN[1:]])
@pytest.mark.parametrize("key", FESTIVE)
def test_the_genre_is_the_one_tmdb_numbers(key, spoken):
    day, genres, another = FESTIVE[key]
    film = a_play(day, genres=spoken)

    def value(play=film, on=day, **fields) -> int:
        titles = {"item-1": Title(2001, "ja", None, None, removed=False, name="Test Movie", **fields)}
        return value_of(key, [play._replace(started_at=on)], titles=titles)

    for genre in genres:
        assert value(genre_ids=[another, genre]) == 1
        assert value(genre_ids=[genre], on=day + timedelta(days=100)) == 0
        assert value(film._replace(completed_at=None), genre_ids=[genre]) == 0
        assert value(film._replace(item_type="Episode", series_id="item-1", series_name="Test Movie"), genre_ids=[genre], is_series=True) == 0
        assert value(film._replace(item_name="Another Movie"), genre_ids=[genre]) == 0  # its id went to that film since
    assert value(genre_ids=[another]) == value(genre_ids=[]) == value(genre_ids=None) == value_of(key, [film]) == 0


@pytest.mark.parametrize(("key", "named"), [
    ("secret_halloween", "Horreur"), ("secret_friday13", "Drama, Horror"), ("secret_valentine", "Romance"),
    ("secret_easter", "Familial"), ("secret_easter", "Family"), ("secret_summer", "Aventure"), ("secret_summer", "ACTION"),
])
@pytest.mark.parametrize("genre_ids", [None, [], [18]])
def test_what_a_name_earned_before_the_numbers_it_still_earns(key, named, genre_ids):
    """No TMDB key, a film TMDB does not know, or one it files elsewhere: nobody loses a trophy."""
    titles = {"item-1": Title(2001, "en", None, None, removed=False, genre_ids=genre_ids)}
    film = a_play(FESTIVE[key][0], genres=named)
    assert value_of(key, [film], titles=titles) == value_of(key, [film]) == 1


def test_only_a_film_of_that_day_makes_the_date_doubtful():
    """Nobody can say when the trophy was earned once another film may have earned it before."""
    day = FESTIVE["secret_halloween"][0]
    film = a_play(day, item_id="known")
    titles = {"known": Title(2001, "ja", None, None, removed=False, name="Test Movie", genre_ids=[27])}

    def date_after(unknown) -> datetime | None:
        progress = RULES["secret_halloween"].read(player_of([unknown, film], titles=titles))
        assert progress.value == 1
        return progress.reached(1)

    unknown = a_play(day - HOUR, item_id="unknown")
    assert date_after(unknown) is None
    assert date_after(unknown._replace(item_type="Episode")) == day
    assert date_after(a_play(day - timedelta(days=30), item_id="unknown")) == day
    assert date_after(a_play(day + HOUR, item_id="unknown")) == day
    assert date_after(unknown._replace(genres="Horror")) == day - HOUR


@pytest.mark.parametrize(("name", "christmas", "counts"), [
    ("Test Movie", True, 1), ("Test Movie", False, 0), ("Test Movie", None, 0),
    # What a title earned before, it still earns, whatever TMDB says.
    ("Un Noël de test", None, 1), ("A Test Christmas", False, 1),
])
def test_a_christmas_film_is_one_by_its_title_or_for_tmdb(name, christmas, counts):
    film = a_play(CHRISTMAS_DAY, item_name=name)
    titles = {"item-1": Title(2001, "en", None, None, removed=False, name=name, christmas=christmas)}
    assert value_of("secret_christmas", [film], titles=titles) == counts
    assert value_of("secret_christmas", [film._replace(completed_at=None)], titles=titles) == 0
    assert value_of("secret_christmas", [film._replace(started_at=CHRISTMAS_DAY - timedelta(days=1))], titles=titles) == 0
    if christmas:  # its id went to a Christmas film since
        assert value_of("secret_christmas", [film._replace(item_name="Another Movie")], titles=titles) == 0
    series = {"item-1": titles["item-1"]._replace(is_series=True)}
    assert value_of("secret_christmas", [film._replace(item_type="Episode", series_id="item-1")], titles=series) == 0


def test_only_another_film_of_that_day_makes_the_date_of_christmas_doubtful():
    titles = {"known": Title(2001, "en", None, None, removed=False, name="Test Movie", christmas=True)}

    def date_after(started: datetime) -> datetime | None:
        plays = [a_play(started, item_id="unknown"), a_play(CHRISTMAS_DAY, item_id="known")]
        return RULES["secret_christmas"].read(player_of(plays, titles=titles)).reached(1)

    assert date_after(CHRISTMAS_DAY - timedelta(hours=5)) is None
    assert date_after(CHRISTMAS_DAY - timedelta(days=1)) == CHRISTMAS_DAY
