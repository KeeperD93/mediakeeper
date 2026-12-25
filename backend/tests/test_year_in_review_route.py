"""The route of the year in review: the signed-in member's own, whatever the request says."""
import pytest

from services.portal.year_in_review import _figures
from tests._adult_marks_helpers import sign_in
from tests._portal_profile_helpers import make_portal_user
from tests._year_in_review_helpers import play, set_clock, utc

URL = "/api/portal/year-in-review"


@pytest.fixture
async def members(client, db_session, monkeypatch) -> dict[str, int]:
    """Alice, signed in, watched in 2025; Bob in 2023 and 2024."""
    set_clock(monkeypatch, _figures, utc(2026, 6, 15, 12))
    ids = {name: (await make_portal_user(db_session, username=name))[0].id for name in ("alice", "bob")}
    play(db_session, utc(2025, 3, 1))
    play(db_session, utc(2023, 3, 1), who="bob")
    play(db_session, utc(2024, 3, 1), who="bob")
    await db_session.commit()
    sign_in(client, "alice")
    return ids


async def test_a_member_reads_their_year(client, members):
    answer = await client.get(URL)
    film = {"title": "Test Movie 1", "media_type": "movie", "tmdb_id": None, "emby_item_id": None, "poster_url": None}
    a_month = {"minutes": 0, "movies": 0, "episodes": 0, "title": None}

    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "years": [2025], "year": 2025, "in_progress": False,
        "minutes": 60, "plays": 1, "movies": 1, "episodes": 0,
        "busiest_month": {"month": "2025-03", "count": 1},
        "days": [60 if day == 31 + 28 else 0 for day in range(365)],
        "hours": [[60 if (day, hour) == (5, 0) else 0 for hour in range(24)] for day in range(7)],  # a Saturday
        "months": [
            {"month": month} | (a_month if month != 3 else {"minutes": 60, "movies": 1, "episodes": 0, "title": film})
            for month in range(1, 13)
        ],
        "genres": [],
        "roots": {"decades": [], "languages": [], "oldest": None},
        "records": {
            "longest_session": 60, "streak": None, "series_finished": 0, "year_before": None, "rewatched": None,
            "first_title": {"title": film, "day": "2025-03-01"}, "requests_served": 0, "evenings_held": 0,
        },
        "trophies": {"count": 0, "hardest": []},
        "levels": {"gained": 0, "reached": 1},
        "best_rank": None,
        "has_rival": False,
        "viewer": "own_pace",
        "top_movies": [film | {"minutes": 60, "seen": 1}],
        "top_series": [],
    }
    assert (await client.get(URL, params={"year": 2025})).json() == answer.json()


@pytest.mark.parametrize("year", [2000, 2023, 2024, 2026, 2027, 9998])
async def test_a_year_they_watched_nothing_in_does_not_exist(client, members, year):
    """The year under way, one to come and one of somebody else alike."""
    answer = await client.get(URL, params={"year": year})

    assert (answer.status_code, answer.json()) == (404, {"detail": "year_not_found"})


@pytest.mark.parametrize("year", ["1999", "0", "-2025", "9999", "20250", "2025.5", "last", ""])
async def test_what_is_no_year_is_refused(client, members, year):
    assert (await client.get(URL, params={"year": year})).status_code == 422


@pytest.mark.parametrize("name", ["user_id", "user", "member", "id", "emby_user_id"])
async def test_nothing_in_the_request_names_somebody_else(client, members, name):
    bob = members["bob"]

    assert (await client.get(URL, params={name: bob})).json()["years"] == [2025]
    assert (await client.get(URL, params={name: bob, "year": 2024})).status_code == 404
    assert (await client.get(f"{URL}/{bob}")).status_code == 404


async def test_a_member_who_never_watched_is_told_so(client, db_session, members):
    await make_portal_user(db_session, username="carol")
    sign_in(client, "carol")

    assert (await client.get(URL)).json() == {"years": [], "year": None}


async def test_nobody_reads_it_without_a_session(client, members):
    client.cookies.clear()

    assert (await client.get(URL)).status_code == 401
