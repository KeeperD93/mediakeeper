"""A member follows series and waits for films: their own, and nobody else's."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from constants.follows import MAX_FOLLOWED_PER_MEMBER
from constants.notifications import NOTIF_FOLLOWED_SERIES
from models.portal.follow import SeriesFollow
from models.portal.notification_settings import UserNotificationSettings
from models.portal.social import ReleaseReminder
from services.portal.follows import _releases, _title
from services.portal.release_day import instance_today
from tests._adult_marks_helpers import add_mark, sign_in
from tests._follows_helpers import (
    FILM,
    SHOW,
    answers_for_tmdb,
    film_details,
    follows,
    in_library,
    show_details,
    waits_for,
)

SERIES_URL = "/api/portal/follows/series"
FILMS_URL = "/api/portal/follows/releases"


@pytest.fixture
def tmdb(monkeypatch):
    return answers_for_tmdb(monkeypatch)


@pytest.fixture
async def alice(client, db_session, make_user):
    user = await make_user("alice", role="viewer")
    sign_in(client, "alice")
    return user


async def _items(client, url: str) -> list[dict]:
    answer = await client.get(url)
    assert answer.status_code == 200, answer.text
    return answer.json()["items"]


async def _in(db, days: int) -> str:
    return (await instance_today(db) + timedelta(days=days)).isoformat()


async def test_a_series_is_followed_listed_then_left(client, db_session, alice, tmdb):
    tmdb.titles[f"tv/{SHOW}"] = show_details()
    detail = f"/api/portal/catalog/detail/tv/{SHOW}"
    assert (await client.get(detail)).json()["followed"] is False

    for _ in range(2):  # Asked twice, it is followed once.
        assert (await client.post(f"{SERIES_URL}/{SHOW}")).json() == {"success": True, "muted": False}

    assert await _items(client, SERIES_URL) == [{
        "tmdb_id": SHOW, "media_type": "tv", "title": f"Test Show {SHOW}", "poster_url": "https://image.tmdb.org/t/p/w500/show.jpg",
    }]
    assert (await client.get(detail)).json()["followed"] is True

    assert (await client.delete(f"{SERIES_URL}/{SHOW}")).status_code == 200
    assert await _items(client, SERIES_URL) == []


async def test_a_film_to_come_is_kept_with_its_poster_and_its_day(client, db_session, alice, tmdb):
    day = await _in(db_session, 40)
    tmdb.titles[f"movie/{FILM}"] = film_details(day=day)
    tmdb.titles["movie/602"] = film_details(602)
    tmdb.titles["movie/603"] = film_details(603, day=await _in(db_session, 3))
    page = (await client.get(f"/api/portal/catalog/detail/movie/{FILM}")).json()
    assert (page["release_day"], page["to_come"], page["followed"]) == (day, True, False)

    for film in (602, FILM, 603):
        assert (await client.post(f"{FILMS_URL}/{film}")).status_code == 200

    items = await _items(client, FILMS_URL)
    # The next one first, and last the one nobody knows the date of.
    assert [item["tmdb_id"] for item in items] == [603, FILM, 602]
    assert items[1] == {
        "tmdb_id": FILM, "media_type": "movie", "title": f"Test Movie {FILM}",
        "poster_url": "https://image.tmdb.org/t/p/w500/film.jpg", "release_date": day, "is_out": False,
    }
    assert items[2]["release_date"] is None
    assert await db_session.scalar(
        select(ReleaseReminder.checked_on).where(ReleaseReminder.tmdb_id == FILM)
    ) == await instance_today(db_session)

    await client.delete(f"{FILMS_URL}/{FILM}")
    assert [item["tmdb_id"] for item in await _items(client, FILMS_URL)] == [603, 602]


async def test_a_film_already_out_or_already_here_is_not_waited_for(client, db_session, alice, tmdb):
    tmdb.titles["movie/610"] = film_details(610, day=await _in(db_session, 0))
    tmdb.titles["movie/611"] = film_details(611, day=await _in(db_session, 5))
    await in_library(db_session, 611)

    out, here = [await client.post(f"{FILMS_URL}/{film}") for film in (610, 611)]

    assert (out.status_code, out.json()["detail"]) == (409, "already_released")
    assert (here.status_code, here.json()["detail"]) == (409, "already_available")
    assert await _items(client, FILMS_URL) == []


@pytest.mark.parametrize("answer", [404, 500, None])
async def test_a_title_tmdb_does_not_give_is_not_kept(client, db_session, alice, tmdb, answer):
    tmdb.titles |= {f"tv/{SHOW}": answer, f"movie/{FILM}": answer}

    for url in (f"{SERIES_URL}/{SHOW}", f"{FILMS_URL}/{FILM}"):
        refused = await client.post(url)
        assert (refused.status_code, refused.json()["detail"]) == (503, "title_unavailable")
    assert await _items(client, SERIES_URL) == await _items(client, FILMS_URL) == []


async def test_nobody_reads_nor_changes_what_another_member_keeps(client, db_session, make_user, alice, tmdb):
    bob = await make_user("bob", role="viewer")
    await follows(db_session, bob.id)
    await waits_for(db_session, bob.id)
    tmdb.titles |= {f"tv/{SHOW}": show_details(), f"movie/{FILM}": film_details()}

    assert await _items(client, SERIES_URL) == await _items(client, FILMS_URL) == []
    for kind, tmdb_id in (("tv", SHOW), ("movie", FILM)):
        assert (await client.get(f"/api/portal/catalog/detail/{kind}/{tmdb_id}")).json()["followed"] is False
    await client.delete(f"{SERIES_URL}/{SHOW}")
    await client.delete(f"{FILMS_URL}/{FILM}")

    sign_in(client, "bob")
    assert len(await _items(client, SERIES_URL)) == len(await _items(client, FILMS_URL)) == 1


@pytest.mark.parametrize("url", [SERIES_URL, FILMS_URL])
async def test_a_visitor_gets_nothing(client, url):
    assert (await client.get(url)).status_code == 401
    assert (await client.post(f"{url}/1")).status_code == 401
    assert (await client.delete(f"{url}/1")).status_code == 401


async def test_a_member_who_hides_adult_titles_neither_keeps_nor_sees_one(client, db_session, alice, tmdb):
    tmdb.titles[f"tv/{SHOW}"] = show_details(adult=True)
    refused = await client.post(f"{SERIES_URL}/{SHOW}")
    assert (refused.status_code, refused.json()["detail"]) == (403, "adult_content_hidden")

    # Marked by an administrator once they were already kept.
    await follows(db_session, alice.id)
    await waits_for(db_session, alice.id)
    await add_mark(db_session, SHOW, "tv")
    await add_mark(db_session, FILM, "movie")
    assert await _items(client, SERIES_URL) == await _items(client, FILMS_URL) == []


async def test_a_member_keeps_so_many_titles_of_a_kind(client, db_session, alice, tmdb, monkeypatch):
    assert MAX_FOLLOWED_PER_MEMBER >= 100
    monkeypatch.setattr(_title, "MAX_FOLLOWED_PER_MEMBER", 1)
    await follows(db_session, alice.id, tmdb_id=1)
    tmdb.titles[f"tv/{SHOW}"] = show_details()
    tmdb.titles[f"movie/{FILM}"] = film_details()

    refused = await client.post(f"{SERIES_URL}/{SHOW}")

    assert (refused.status_code, refused.json()["detail"]) == (409, "too_many_followed")
    assert (await client.post(f"{FILMS_URL}/{FILM}")).status_code == 200


async def test_a_member_who_turned_the_notification_off_is_told_so(client, db_session, alice, tmdb):
    tmdb.titles |= {f"tv/{SHOW}": show_details(), f"movie/{FILM}": film_details()}
    db_session.add(UserNotificationSettings(user_id=alice.id, situations={NOTIF_FOLLOWED_SERIES: False}))
    await db_session.commit()

    assert (await client.post(f"{SERIES_URL}/{SHOW}")).json()["muted"] is True
    assert (await client.post(f"{FILMS_URL}/{FILM}")).json()["muted"] is False


async def test_a_double_click_keeps_the_title_once(client, db_session, alice, tmdb, monkeypatch):
    """The second click finds nothing yet, then meets the row of the first."""
    await follows(db_session, alice.id)
    await waits_for(db_session, alice.id)
    tmdb.titles |= {f"tv/{SHOW}": show_details(), f"movie/{FILM}": film_details()}

    async def not_yet(*_args):
        return False

    monkeypatch.setattr("services.portal.follows._series.is_followed", not_yet)
    monkeypatch.setattr(_releases, "is_followed", not_yet)

    assert (await client.post(f"{SERIES_URL}/{SHOW}")).status_code == 200
    assert (await client.post(f"{FILMS_URL}/{FILM}")).status_code == 200
    for kept in (SeriesFollow, ReleaseReminder):
        assert await db_session.scalar(select(func.count(kept.id))) == 1


async def test_a_reminder_an_older_version_took_for_a_series_is_not_a_film(client, db_session, alice):
    db_session.add(ReleaseReminder(user_id=alice.id, tmdb_id=FILM, media_type="tv"))
    await waits_for(db_session, alice.id, 602)

    assert [item["tmdb_id"] for item in await _items(client, FILMS_URL)] == [602]


@pytest.mark.parametrize("tmdb_id", ["0", "-1", "2147483648", "abc"])
async def test_a_number_no_title_can_have_is_refused(client, alice, tmdb_id):
    for url in (SERIES_URL, FILMS_URL):
        assert (await client.post(f"{url}/{tmdb_id}")).status_code == 422
        assert (await client.delete(f"{url}/{tmdb_id}")).status_code == 422
