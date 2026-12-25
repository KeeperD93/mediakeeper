"""A member follows series and waits for films: their own, and nobody else's."""
import asyncio
import json
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select, update

import main
from constants.follows import MAX_FOLLOWED_PER_MEMBER
from constants.notifications import NOTIF_FOLLOWED_SERIES
from core.database import get_db
from core.pagination import encode_cursor
from models.portal.follow import SeriesFollow
from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from models.portal.social import ReleaseReminder
from services.portal import adult_marks_cache, media_title_localize
from services.portal.follows import _pages, _releases, _title
from services.portal.release_day import instance_today
from services.settings import set_setting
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
LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"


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


async def _page(client, url: str, cursor: str | None = None) -> tuple[list[int], str | None]:
    answer = await client.get(url, params={"cursor": cursor} if cursor else None)
    assert answer.status_code == 200, answer.text
    page = answer.json()
    return [item["tmdb_id"] for item in page["items"]], page["next_cursor"]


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


async def test_a_title_let_go_of_between_two_pages_hides_no_other(client, db_session, alice, monkeypatch):
    monkeypatch.setattr(_pages, "TITLES_PER_PAGE", 2)
    for show in range(1, 6):
        await follows(db_session, alice.id, tmdb_id=show)

    first, cursor = await _page(client, SERIES_URL)
    await client.delete(f"{SERIES_URL}/{first[-1]}")
    second, cursor = await _page(client, SERIES_URL, cursor)
    third, end = await _page(client, SERIES_URL, cursor)

    assert (first, second, third, end) == ([5, 4], [3, 2], [1], None)


async def test_the_films_come_by_pages_in_the_order_they_come_out(client, db_session, alice, monkeypatch):
    monkeypatch.setattr(_pages, "TITLES_PER_PAGE", 2)
    today = await instance_today(db_session)
    for film, days in ((601, None), (602, 9), (603, 5), (604, 5), (605, None)):
        day = None if days is None else _releases.stored_day(today + timedelta(days=days))
        await waits_for(db_session, alice.id, film, day=day)

    first, cursor = await _page(client, FILMS_URL)
    second, cursor = await _page(client, FILMS_URL, cursor)
    third, end = await _page(client, FILMS_URL, cursor)

    assert (first, second, third, end) == ([603, 604], [602, 601], [605], None)


async def test_the_films_still_to_come_go_before_those_that_never_landed(client, db_session, alice):
    today = await instance_today(db_session)
    for film, days, notified in ((601, -40, True), (602, 0, False), (603, 5, False), (604, None, False)):
        day = None if days is None else _releases.stored_day(today + timedelta(days=days))
        await waits_for(db_session, alice.id, film, day=day, notified=notified)

    items = await _items(client, FILMS_URL)

    assert [(item["tmdb_id"], item["is_out"]) for item in items] == [(602, True), (603, False), (604, False), (601, True)]


async def test_a_page_is_full_whatever_the_member_hides(client, db_session, alice, monkeypatch):
    monkeypatch.setattr(_pages, "TITLES_PER_PAGE", 2)
    for show in range(1, 5):
        await follows(db_session, alice.id, tmdb_id=show)
    await add_mark(db_session, 4, "tv")

    first, cursor = await _page(client, SERIES_URL)

    assert (first, (await _page(client, SERIES_URL, cursor))[0]) == ([3, 2], [1])


@pytest.mark.parametrize("cursor", ["x", {"id": 3}, {"place": "a"}, {"place": [None]}, {"place": {"a": 1}}])
async def test_a_cursor_that_is_not_ours_starts_the_list_over(client, db_session, alice, cursor):
    await follows(db_session, alice.id)
    await waits_for(db_session, alice.id)
    forged = cursor if isinstance(cursor, str) else encode_cursor(cursor)

    assert await _page(client, SERIES_URL, forged) == ([SHOW], None)
    assert await _page(client, FILMS_URL, forged) == ([FILM], None)


@pytest.fixture
def connection_held(client, monkeypatch) -> Callable[[], bool]:
    """Whether a session of the request has a connection in hand."""
    sessions = []

    async def recorded_db():
        async with adult_marks_cache.AsyncSessionLocal() as session:
            sessions.append(session)
            yield session

    monkeypatch.setitem(main.app.dependency_overrides, get_db, recorded_db)
    return lambda: any(session.in_transaction() for session in sessions)


async def test_tmdb_names_one_page_at_a_time_and_holds_nobody_back(client, db_session, alice, connection_held, monkeypatch):
    """Read in another language than that of the instance: each title is a question to TMDB."""
    asked = []

    async def named(_kind, tmdb_id, _db, locale):
        asked.append((tmdb_id, connection_held()))
        if tmdb_id == 2:
            await asyncio.sleep(30)
        return {"title": f"Test Show {tmdb_id} [{locale}]"}

    monkeypatch.setattr(media_title_localize, "get_media_detail", named)
    monkeypatch.setattr(media_title_localize, "_title_cache", {})
    monkeypatch.setattr("services.tmdb._cached_key", "")
    await set_setting(db_session, "tmdb.api_key", "test-key")
    monkeypatch.setattr(_pages, "TITLES_PER_PAGE", 2)
    monkeypatch.setattr(_pages, "_NAMES_WAIT_SECONDS", 0.05)
    for show in (1, 2, 3):
        await follows(db_session, alice.id, tmdb_id=show)

    async with asyncio.timeout(10):
        answer = await client.get(SERIES_URL, headers={"X-MK-Locale": "en"})

    # The one it did not name in time bears the name that was kept.
    assert [item["title"] for item in answer.json()["items"]] == ["Test Show 3 [en]", "Test Show 2"]
    # Held meanwhile, fifteen connections would leave every other page without one.
    assert asked == [(3, False), (2, False)]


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


async def test_an_adult_title_kept_before_they_are_hidden_is_no_longer_listed(client, db_session, alice, tmdb):
    async def hides_them(value: bool) -> None:
        await db_session.execute(update(UserProfile).values(hide_adult=value))
        await db_session.commit()

    tmdb.titles |= {f"tv/{SHOW}": show_details(adult=True), f"movie/{FILM}": film_details(adult=True)}
    await hides_them(False)
    for url in (f"{SERIES_URL}/{SHOW}", f"{FILMS_URL}/{FILM}"):
        assert (await client.post(url)).status_code == 200
    assert len(await _items(client, SERIES_URL)) == len(await _items(client, FILMS_URL)) == 1

    await hides_them(True)

    assert await _items(client, SERIES_URL) == await _items(client, FILMS_URL) == []


async def test_a_member_keeps_so_many_titles_of_a_kind(client, db_session, alice, tmdb, monkeypatch):
    monkeypatch.setattr(_title, "MAX_FOLLOWED_PER_MEMBER", 1)
    tmdb.titles |= {f"tv/{SHOW}": show_details(), f"movie/{FILM}": film_details()}

    await follows(db_session, alice.id, tmdb_id=1)
    refused = await client.post(f"{SERIES_URL}/{SHOW}")
    assert (refused.status_code, refused.json()["detail"]) == (409, "too_many_series")

    assert (await client.post(f"{FILMS_URL}/{FILM}")).status_code == 200
    refused = await client.post(f"{FILMS_URL}/602")
    assert (refused.status_code, refused.json()["detail"]) == (409, "too_many_reminders")


@pytest.mark.parametrize(("language", "separator"), [("fr", " "), ("en", ",")])
def test_a_refusal_says_how_many_can_be_kept(language, separator):
    texts = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["portal"]["follows"]["errors"]
    most = f"{MAX_FOLLOWED_PER_MEMBER:,}".replace(",", separator)

    for code in ("too_many_series", "too_many_reminders"):
        assert f" {most} " in texts[code]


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
