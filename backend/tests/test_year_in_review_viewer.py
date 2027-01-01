"""The kind of viewer a year makes: each rule holds from its bound on, and the first one wins."""
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from constants.year_in_review import ViewerKind
from services.portal.year_in_review import _figures
from services.portal.year_in_review._roots import Roots
from services.portal.year_in_review._viewer import Habits, viewer_kind
from tests._portal_profile_helpers import make_portal_user
from tests._year_in_review_helpers import (
    HOUR,
    episode,
    imported,
    in_index,
    in_paris,
    play,
    review_of,
    set_clock,
    utc,
)

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"


def _week(**at: int) -> list[list[int]]:
    """Seconds by hour of a Monday: ``h23=20``."""
    monday = [at.get(f"h{hour}", 0) for hour in range(24)]
    return [monday, *[[0] * 24] * 6]


def _roots(decades: dict[int, int] | None = None, languages: int = 1) -> Roots:
    told = Counter(decades or {2010: 9})
    return Roots(told, frozenset(f"l{n}" for n in range(languages)), Counter(), None, told.total())


# Afternoons, half movies and half series, of one kind: nothing to set them apart.
NOBODY = Habits(
    minutes=600, watched=600, hours=_week(h14=600), long_days=0, movie_minutes=300, series_minutes=300, roots=_roots(),
    genres=[21, 20],
)


@pytest.mark.parametrize(("kind", "holds", "misses"), [
    (ViewerKind.NIGHT_OWL, {"hours": _week(h23=100, h0=50, h5=50, h14=400)}, {"hours": _week(h23=199, h6=1, h22=400)}),
    (ViewerKind.EARLY_BIRD, {"hours": _week(h6=100, h11=100, h14=400)}, {"hours": _week(h6=199, h5=1, h12=400)}),
    (ViewerKind.MARATHONER, {"long_days": 5}, {"long_days": 4}),
    (ViewerKind.NOSTALGIC, {"roots": _roots({1990: 1, 2000: 2})}, {"roots": _roots({1990: 1, 2000: 3})}),
    (ViewerKind.GLOBETROTTER, {"roots": _roots(languages=6)}, {"roots": _roots(languages=5)}),
    (ViewerKind.MOVIE_LOVER, {"movie_minutes": 400, "series_minutes": 200}, {"movie_minutes": 399, "series_minutes": 201}),
    (ViewerKind.SERIES_FAN, {"movie_minutes": 120, "series_minutes": 480}, {"movie_minutes": 121, "series_minutes": 479}),
    (ViewerKind.EXPLORER, {"genres": [20, 20]}, {"genres": [21]}),
])
def test_each_rule_holds_from_its_bound_on(kind, holds, misses):
    assert viewer_kind(replace(NOBODY, **holds)) is kind
    assert viewer_kind(replace(NOBODY, **misses)) is ViewerKind.OWN_PACE


def test_the_first_rule_that_holds_wins():
    everything = replace(
        NOBODY, hours=_week(h23=300, h8=300), long_days=9, roots=_roots({1950: 9}, languages=9), movie_minutes=600, series_minutes=0,
        genres=[10],
    )
    assert viewer_kind(everything) is ViewerKind.NIGHT_OWL
    assert viewer_kind(replace(everything, hours=_week(h8=300))) is ViewerKind.EARLY_BIRD
    assert viewer_kind(replace(everything, hours=[])) is ViewerKind.MARATHONER


def test_a_short_year_does_not_tell():
    assert viewer_kind(replace(NOBODY, minutes=599, long_days=9)) is ViewerKind.OWN_PACE


def test_what_nobody_knows_makes_no_kind():
    unknown = replace(NOBODY, hours=[], roots=Roots(Counter(), frozenset(), Counter(), None, 0), movie_minutes=0, series_minutes=0, genres=[])
    assert viewer_kind(unknown) is ViewerKind.OWN_PACE


@pytest.mark.parametrize("language", ["fr", "en"])
def test_the_portal_has_a_name_and_a_reason_for_each_kind(language):
    told = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["portal"]["wrapped"]["viewer"]

    assert told.keys() == set(ViewerKind)
    assert all(kind["name"] and kind["why"] for kind in told.values())


@pytest.fixture
async def alice(db_session, monkeypatch):
    set_clock(monkeypatch, _figures, utc(2026, 6, 15, 12))
    await in_paris(db_session)
    return await make_portal_user(db_session, username="alice")


async def test_a_year_of_late_evenings_makes_a_night_owl(db_session, alice):
    for day in range(1, 7):
        play(db_session, utc(2025, 2, day, 22), film=day, seconds=2 * HOUR)  # eleven in the evening in Paris

    assert (await review_of(db_session, alice, 2025))["viewer"] == "night_owl"


async def test_imported_nights_make_no_night_owl(db_session, alice):
    for day in range(1, 7):
        imported(db_session, utc(2025, 2, day, 22), film=day, seconds=2 * HOUR)

    assert (await review_of(db_session, alice, 2025))["viewer"] == "movie_lover"


async def test_an_import_counts_in_the_time_of_a_night_owl_and_never_in_their_nights(db_session, alice):
    """A quarter of the year at night for certain, though near half of what has an hour."""
    for day in range(1, 4):
        play(db_session, utc(2025, 2, day, 22), film=day)  # eleven in the evening in Paris
    for day in range(4, 8):
        play(db_session, utc(2025, 2, day, 13), film=day)
    for day in range(8, 13):
        imported(db_session, utc(2025, 2, day, 22), film=day)

    review = await review_of(db_session, alice, 2025)

    assert review["hours"] and review["viewer"] == "movie_lover"


async def test_a_third_of_the_time_is_told_to_the_second(db_session, alice):
    """Half a minute past midnight, four nights of the week: none of them is a minute of its own."""
    for day in range(1, 5):
        play(db_session, utc(2025, 2, day, 22), film=day, seconds=HOUR + 30)
    play(db_session, utc(2025, 2, 10, 13), film=9, seconds=8 * (HOUR + 30))

    assert (await review_of(db_session, alice, 2025))["viewer"] == "night_owl"


async def test_a_title_nobody_knows_the_year_of_is_no_proof_of_an_old_one(db_session, alice):
    for day in range(1, 11):
        play(db_session, utc(2025, 2, day, 13), film=day, seconds=2 * HOUR)
    for film in (1, 2, 3):
        in_index(db_session, f"film-{film}", 100 + film, f"Test Movie {film}", production_year=1960, enriched_at=utc(2020, 1, 1))
    assert (await review_of(db_session, alice, 2025))["viewer"] == "movie_lover"

    in_index(db_session, "film-4", 104, "Test Movie 4", production_year=1999, enriched_at=utc(2020, 1, 1))
    assert (await review_of(db_session, alice, 2025))["viewer"] == "nostalgic"


async def test_the_figures_of_the_year_reach_the_rules(db_session, alice):
    """One year for each of what they look at."""
    for day in range(1, 6):  # long days
        for number in range(2):
            episode(db_session, utc(2020, 2, day, 11 + 4 * number), number=day * 10 + number, seconds=4 * HOUR)
    for day in range(1, 7):
        play(db_session, utc(2021, 2, day, 13), film=day, seconds=2 * HOUR)
        in_index(db_session, f"film-{day}", 100 + day, f"Test Movie {day}", production_year=1960, original_language="en", enriched_at=utc(2020, 1, 1))
        play(db_session, utc(2022, 2, day, 13), film=10 + day, seconds=2 * HOUR)
        in_index(
            db_session, f"film-{10 + day}", 200 + day, f"Test Movie {10 + day}", production_year=2020,
            original_language=("en", "fr", "ja", "ko", "es", "da")[day - 1], enriched_at=utc(2020, 1, 1),
        )
        play(db_session, utc(2023, 2, day, 13), film=20 + day, seconds=2 * HOUR)
        episode(db_session, utc(2024, 2, day, 13), number=day, seconds=2 * HOUR)

    kinds = [(await review_of(db_session, alice, year))["viewer"] for year in range(2020, 2025)]

    assert kinds == ["marathoner", "nostalgic", "globetrotter", "movie_lover", "series_fan"]
