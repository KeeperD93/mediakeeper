"""Where the titles of a year come from, the languages they were heard in, and the best place it brought in the ranking."""
import random

import pytest
from sqlalchemy import event

from models.portal.profile import UserProfile
from models.portal.removed_title import RemovedTitle
from models.portal.xp_ledger import XpLedger
from services.portal import monthly_ranking
from services.portal.monthly_ranking import finished_month_rankings
from services.portal.year_in_review import _figures
from services.portal.year_in_review._awards import year_rankings
from tests._portal_profile_helpers import make_portal_user
from tests._year_in_review_helpers import (
    PARIS,
    episode,
    in_index,
    in_paris,
    play,
    review_of,
    set_clock,
    utc,
)

NOW = utc(2026, 6, 15, 12)


@pytest.fixture
async def alice(db_session, monkeypatch):
    for module in (_figures, monthly_ranking):
        set_clock(monkeypatch, module, NOW)
    return await make_portal_user(db_session, username="alice")


def _know(db, item_id: str, tmdb_id: int, title: str, year: int | None, language: str | None) -> None:
    in_index(db, item_id, tmdb_id, title, production_year=year, original_language=language, enriched_at=utc(2024, 1, 1))


async def test_the_titles_of_a_year_are_told_by_decade(db_session, alice):
    for film in range(1, 6):
        play(db_session, utc(2025, 3, film), film=film)
    play(db_session, utc(2025, 3, 6), film=1)  # again
    play(db_session, utc(2025, 3, 7), film=6, completed_at=None)
    for number in (1, 2):
        episode(db_session, utc(2025, 4, number), number=number)
    _know(db_session, "film-1", 101, "Test Movie 1", 1942, "en")
    _know(db_session, "film-2", 102, "Test Movie 2", 1949, "fr")
    _know(db_session, "film-3", 102, "Test Movie 3", 1949, "fr")  # another copy of the second
    _know(db_session, "film-4", 104, "Test Movie 4", None, "xx")  # nobody knows its year, and nobody talks in it
    _know(db_session, "film-5", 105, "Another Movie", 1900, "de")  # the id went to another title
    _know(db_session, "film-6", 106, "Test Movie 6", 1910, "it")  # given up
    _know(db_session, "show-1", 201, "Test Show 1", 2008, "en")

    roots = (await review_of(db_session, alice, 2025))["roots"]

    assert roots["decades"] == [{"decade": 1940, "titles": 2}, {"decade": 2000, "titles": 1}]
    assert roots["languages"] == []  # those they were made in are not told: nobody knows what was heard
    assert (roots["oldest"]["title"]["title"], roots["oldest"]["year"]) == ("Test Movie 1", 1942)


async def test_a_title_gone_from_the_library_keeps_its_roots(db_session, alice):
    play(db_session, utc(2025, 3, 1))
    db_session.add(RemovedTitle(
        emby_item_id="film-1", tmdb_id=101, media_type="movie", title="Test Movie 1", removed_at=utc(2025, 6, 1),
        production_year=1931, original_language="ja", enriched_at=utc(2024, 1, 1),
    ))

    roots = (await review_of(db_session, alice, 2025))["roots"]

    assert roots["decades"] == [{"decade": 1930, "titles": 1}]
    assert roots["oldest"]["title"]["poster_url"] is None


async def test_titles_nobody_knows_have_no_roots(db_session, alice):
    play(db_session, utc(2025, 3, 1))

    assert (await review_of(db_session, alice, 2025))["roots"] == {"decades": [], "languages": [], "oldest": None}


async def _heard(db, member) -> dict[str, int]:
    return {told["language"]: told["titles"] for told in (await review_of(db, member, 2025))["roots"]["languages"]}


async def test_the_languages_of_a_year_are_those_its_titles_were_heard_in(db_session, alice):
    """However the file spells them, and once per title: a film seen again, or a series, is one."""
    for day, (film, language) in enumerate(((1, "fre"), (1, "fr"), (2, "fra"), (2, "eng"), (3, "fr-FR")), 1):
        play(db_session, utc(2025, 3, day), film=film, audio_language=language)
    for number in (1, 2):
        episode(db_session, utc(2025, 4, number), number=number, audio_language="fre")
    play(db_session, utc(2025, 5, 1), film=9, audio_language="jpn", completed_at=None)  # given up
    for film in (1, 2, 3):
        _know(db_session, f"film-{film}", 100 + film, f"Test Movie {film}", 2020, "en")

    review = await review_of(db_session, alice, 2025)

    assert review["roots"]["languages"] == [{"language": "fr", "titles": 4}, {"language": "en", "titles": 1}]


@pytest.mark.parametrize("unknown", [
    {"audio_language": None},
    {"audio_language": "und"},
    # Recorded by an older version: the first track of the file, heard or not.
    {"audio_language": "eng", "file_name": None},
    {"audio_language": "eng", "file_name": None, "language_certain": False},
], ids=["untold", "undetermined", "first track", "in doubt"])
async def test_the_languages_wait_for_nine_plays_in_ten_to_tell_theirs(db_session, alice, unknown):
    for film in range(1, 10):
        play(db_session, utc(2025, 3, film), film=film, audio_language="fre")
    play(db_session, utc(2025, 3, 10), film=10, **unknown)
    assert await _heard(db_session, alice) == {"fr": 9}

    play(db_session, utc(2025, 3, 11), film=11, **unknown)
    assert await _heard(db_session, alice) == {}


async def test_one_episode_does_not_answer_for_its_whole_series(db_session, alice):
    episode(db_session, utc(2025, 3, 1), number=1, audio_language="fre")
    for number in range(2, 6):
        episode(db_session, utc(2025, 3, number), number=number, audio_language="jpn", file_name=None)

    assert await _heard(db_session, alice) == {}


async def test_an_older_play_counts_when_its_language_is_certain(db_session, alice):
    play(db_session, utc(2025, 3, 1), audio_language="fre", file_name=None, language_certain=True)

    assert await _heard(db_session, alice) == {"fr": 1}


def _earn(db, member, at, xp: int, action: str = "watch_movie") -> None:
    db.add(XpLedger(user_id=member[0].id, action=action, reference=f"{at}-{xp}-{len(db.new)}", xp=xp, created_at=at))


async def test_the_best_place_is_the_first_month_it_was_held(db_session, alice):
    bob, carol = [await make_portal_user(db_session, username=name) for name in ("bob", "carol")]
    play(db_session, utc(2025, 3, 1))
    play(db_session, utc(2026, 3, 1))
    for month, alices, bobs in ((3, 10, 20), (5, 30, 20), (8, 30, 20)):
        _earn(db_session, alice, utc(2025, month, 2), alices)
        _earn(db_session, bob, utc(2025, month, 2), bobs)
    _earn(db_session, alice, utc(2025, 1, 2), 99)  # alone that month
    _earn(db_session, alice, utc(2025, 3, 3), 500, action="achievement")  # no activity
    _earn(db_session, alice, utc(2026, 6, 2), 99)  # a month that is not over
    _earn(db_session, carol, utc(2026, 6, 2), 1)

    assert (await review_of(db_session, alice, 2025))["best_rank"] == {"rank": 1, "month": "2025-05"}
    assert (await review_of(db_session, alice, 2026))["best_rank"] is None


async def test_a_private_member_has_no_place(db_session, alice):
    bob = await make_portal_user(db_session, username="bob")
    play(db_session, utc(2025, 3, 1))
    for member in (alice, bob):
        _earn(db_session, member, utc(2025, 3, 2), 10)
    (await db_session.get(UserProfile, alice[1].id)).is_public = False

    assert (await review_of(db_session, alice, 2025))["best_rank"] is None


@pytest.mark.parametrize("year", [2024, 2025, 2026])
async def test_the_months_are_ranked_as_the_trophies_rank_them(db_session, alice, year):
    """Equal totals, midnights in Paris, months without anybody, one under way."""
    await in_paris(db_session)
    draw = random.Random(year)  # noqa: S311 -- a repeatable draw, nothing secret
    members = [alice, *[await make_portal_user(db_session, username=f"member{n}", is_public=n != 2) for n in range(5)]]
    for member in members:
        for _ in range(60):
            at = utc(draw.choice((2024, 2025, 2026)), draw.choice((1, 2, 5, 6, 12)), draw.choice((1, 15, 28)), draw.choice((0, 22, 23)), 30)
            _earn(db_session, member, at, draw.choice((0, 5, 10)))
    await db_session.commit()

    ranked = await year_rankings(db_session, year, NOW, PARIS)

    assert ranked
    assert ranked == {month: entries for month, entries in (await finished_month_rankings(db_session)).items() if month[0] == year}


async def test_the_months_of_a_year_are_read_in_one_question(db_session, alice):
    for month in range(1, 13):
        _earn(db_session, alice, utc(2025, month, 5), 10)
    await db_session.commit()
    asked = []
    event.listen(db_session.bind.sync_engine, "before_cursor_execute", lambda *args: asked.append(args[2]))

    assert len(await year_rankings(db_session, 2025, NOW, PARIS)) == 12
    assert len([one for one in asked if "FROM xp_ledger" in one]) == 1
    assert await year_rankings(db_session, NOW.year + 1, NOW, PARIS) == {}
