"""The age rating and the platforms of a title are those of one country, never of another."""
import pytest

from services.portal.discover_details_enrich import (
    pick_certification,
    pick_watch_providers,
)

FILM = {"release_dates": {"results": [
    {"iso_3166_1": "AD", "release_dates": [{"certification": "18"}]},
    {"iso_3166_1": "DE", "release_dates": [{"certification": ""}, {"certification": "16 "}]},
    {"iso_3166_1": "FR", "release_dates": [{"certification": "12"}]},
    {"iso_3166_1": "JP", "release_dates": [{"certification": None}]},
    {"iso_3166_1": "US", "release_dates": [{"certification": "R"}]},
]}}
SERIES = {"content_ratings": {"results": [
    {"iso_3166_1": "US", "rating": "TV-MA"}, {"iso_3166_1": "FR", "rating": "16"}, {"iso_3166_1": "DE", "rating": ""},
]}}


@pytest.mark.parametrize(("country", "film", "series"), [
    ("FR", "12", "16"), ("DE", "16", ""), ("US", "R", "TV-MA"),
    # Known of, without a rating; then not known of at all, and still to choose.
    ("JP", "", ""), ("BR", "", ""), ("", "", ""),
])
def test_the_rating_is_the_one_of_the_country_or_none(country, film, series):
    assert pick_certification(FILM, "movie", country) == film
    assert pick_certification(SERIES, "tv", country) == series


@pytest.mark.parametrize("payload", [{}, {"release_dates": None, "content_ratings": None}])
def test_a_title_without_ratings_has_none(payload):
    assert pick_certification(payload, "movie", "FR") == pick_certification(payload, "tv", "FR") == ""


def _on(name: str) -> dict:
    return {"flatrate": [{"provider_name": name, "logo_path": "/logo.png"}], "link": f"https://example.com/{name}"}


@pytest.mark.parametrize(("country", "names"), [
    ("FR", ["Test FR"]), ("DE", ["Test DE"]), ("US", ["Test US"]), ("JP", None), ("", None),
])
def test_where_to_watch_is_in_the_country_or_nowhere(country, names):
    title = {"watch/providers": {"results": {place: _on(f"Test {place}") for place in ("AD", "DE", "FR", "US")}}}

    offered = pick_watch_providers(title, country)

    assert [entry["name"] for entry in offered["flatrate"]] == names if names else offered == {}


@pytest.mark.parametrize("payload", [{}, {"watch/providers": None}, {"watch/providers": {"results": {"FR": {}}}}])
def test_a_title_offered_nowhere(payload):
    assert pick_watch_providers(payload, "FR") == {}
