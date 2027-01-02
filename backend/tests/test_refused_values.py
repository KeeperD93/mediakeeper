"""Values no screen sends: a number no column holds, half an emoji, the end of the calendar. Refused, in one line of the
log that repeats none of them. SQLite takes most of them: what the database refuses is tried on PostgreSQL."""
import json
import logging
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from starlette.websockets import WebSocket

import main
from core import database
from models.notification_log import NotificationLog
from models.portal.news import News
from models.portal.profile import UserProfile
from models.subtitle_history import SubtitleDownload
from tests._portal_profile_helpers import (
    PORTAL_COOKIE,
    make_portal_user,
    portal_token,
)
from tests._postgres_database import needs_postgres
from tests._session_tokens import session_token

NULL, HALF, HUGE = "a\x00b", "half \ud83d", 10**12
SENT = "a-text-nobody-else-writes"
FIRST_DAY, NO_END = "0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-12:00"
SOON = (datetime.now(UTC) + timedelta(days=3)).isoformat()
LATER = (datetime.now(UTC) + timedelta(days=4)).isoformat()


@pytest.fixture
async def ada(client, db_session, admin_user) -> int:
    """An administrator of both sides, signed in, and their id."""
    db_session.add(UserProfile(user_id=admin_user.id, display_name="Ada", role="admin", account_active=True))
    await db_session.commit()
    client.cookies.set("mk_token", session_token(admin_user.username, "admin"))
    client.cookies.set(PORTAL_COOKIE, portal_token(admin_user.username))
    return admin_user.id


@needs_postgres
@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", f"/api/portal/admin/debug/users/{HUGE}/achievements", None),
    ("DELETE", f"/api/portal/push/devices/{HUGE}", None),
    ("PUT", f"/api/portal/news/{HUGE}", {"title": "News"}),
    ("POST", "/api/stats/users/emby-1/merge", {"target_user_id": HALF}),
    ("POST", "/api/alerts/seen/a%00b", None),
    ("GET", "/api/stats/user_profile?user_id=a%00b", None),
    ("POST", "/api/stats/users/emby-1/merge", {"target_user_id": NULL}),
], ids=["a debug page", "a phone", "a news", "half an emoji", "a null in the address", "a null in a question", "a member"])
async def test_what_the_database_cannot_hold_is_refused_in_one_line(client, ada, caplog, method, path, body):
    with caplog.at_level(logging.WARNING):
        # As bytes: the client of the tests cannot write half an emoji by itself.
        answer = await client.request(method, path, content=json.dumps(body), headers={"Content-Type": "application/json"})
    assert (answer.status_code, answer.json()["detail"]) == (422, "invalid_value")
    [line] = [record for record in caplog.records if record.levelno >= logging.WARNING]
    told = line.getMessage()
    assert line.exc_info is None
    assert told.startswith("[DB] ") and "\n" not in told and len(told) < 400
    assert str(HUGE) not in told.split("):")[1]


@needs_postgres
async def test_an_error_of_ours_is_still_one(client, db_session, ada, caplog, monkeypatch):
    """A division by zero is of the same family for PostgreSQL."""
    with pytest.raises(DBAPIError) as broken:
        await db_session.execute(text("SELECT 1/0"))
    monkeypatch.setattr("api.alerts.insert_into", Mock(side_effect=broken.value))
    site = AsyncClient(transport=ASGITransport(app=main.app, raise_app_exceptions=False), base_url="http://test", headers=client.headers, cookies=client.cookies)
    with caplog.at_level(logging.WARNING):
        answer = await site.post("/api/alerts/seen/alert-1")
    assert (answer.status_code, "detail" in answer.json()) == (500, False)
    assert any(record.exc_info for record in caplog.records)


@needs_postgres
async def test_a_socket_gives_no_answer_to_a_refused_value(db_session):
    """It has neither a method nor a status: the error goes on, and the connection closes on it."""
    with pytest.raises(DBAPIError) as broken:
        await db_session.execute(select(News.id).where(News.id == HUGE))
    handler = main.app.exception_handlers[DBAPIError]
    with pytest.raises(DBAPIError):
        await handler(WebSocket({"type": "websocket", "path": "/ws", "headers": []}, None, None), broken.value)


@needs_postgres
async def test_an_error_of_the_database_repeats_no_value(db_session):
    """Whatever refused it, a full disk as well."""
    async with database.engine.connect() as connection:
        with pytest.raises(DBAPIError) as broken:
            await connection.execute(text("INSERT INTO push_subscriptions (p256dh) VALUES (:key)"), {"key": SENT})
    assert SENT not in str(broken.value)
    assert "INSERT INTO push_subscriptions" in str(broken.value)


def test_no_engine_repeats_what_a_query_holds():
    assert [one.sync_engine.hide_parameters for one in (database.engine, database.engine_apart)] == [True, True]


_EVENT = {"title": "Evening", "kind": "public", "tmdb_ids": [{"tmdb_id": 1, "media_type": "movie", "title": "Test Movie"}]}
_BONUS = {"name": "Double", "multiplier": 2}


_DATED = pytest.mark.parametrize(("method", "path", "body"), [
    ("POST", "/api/portal/admin/xp-events", lambda at: {**_BONUS, "starts_at": at, "ends_at": LATER}),
    ("POST", "/api/portal/events/seasonal", lambda at: {"name": "Winter", "start_date": SOON, "end_date": at}),
    ("POST", "/api/portal/events/parties", lambda at: {"title": "Party", "scheduled_at": at}),
    ("POST", "/api/portal/events/rooms", lambda at: {**_EVENT, "scheduled_at": at}),
    ("POST", "/api/portal/news", lambda at: {"title": "News", "content": "<p>x</p>", "start_at": at}),
    ("PATCH", "/api/portal/admin/users/1/access", lambda at: {"end": at}),
    ("POST", "/api/security/blocks", lambda at: {"username": "mallory", "permanent": False, "blocked_until": at}),
], ids=["a bonus", "a season", "a party", "an evening", "a news", "an access", "a block"])


@_DATED
async def test_the_first_day_of_the_calendar_is_no_date(client, ada, method, path, body):
    assert (await client.request(method, path, json=body(FIRST_DAY))).status_code == 422


@_DATED
async def test_the_last_one_breaks_nothing(client, ada, method, path, body):
    assert (await client.request(method, path, json=body(NO_END))).status_code < 500


async def test_what_ends_in_9999_never_ends(client, db_session, ada):
    """The usual way to say so, and the only one where an end is asked for."""
    _, profile = await make_portal_user(db_session, username="alice")
    said = "9999-12-31T22:59:00.000Z"  # by a page in Paris
    access = await client.patch(f"/api/portal/admin/users/{profile.id}/access", json={"end": said})
    bonus = await client.post("/api/portal/admin/xp-events", json={**_BONUS, "starts_at": SOON, "ends_at": said})
    assert (access.status_code, bonus.status_code) == (200, 200)
    assert bonus.json()["ends_at"] == "8999-12-31T22:59:00+00:00"
    await db_session.refresh(profile)
    assert profile.access_end_date.year == 8999


async def test_a_bonus_without_a_zone_is_one_of_utc(client, ada):
    answer = await client.post("/api/portal/admin/xp-events", json={**_BONUS, "starts_at": "2030-01-01T10:00:00", "ends_at": "2030-01-02T10:00:00Z"})
    assert (answer.status_code, answer.json()["starts_at"]) == (200, "2030-01-01T10:00:00+00:00")


@pytest.mark.parametrize("field", ["title", "content", "type", "pinned"])
async def test_a_news_is_never_emptied_by_a_change(client, db_session, ada, field):
    item = News(title="Hello", content="<p>x</p>", type="other", author_id=ada)
    db_session.add(item)
    await db_session.commit()
    assert (await client.put(f"/api/portal/news/{item.id}", json={field: None})).status_code == 422
    assert (await client.put(f"/api/portal/news/{item.id}", json={"title": "Still here"})).status_code == 200


async def test_a_trophy_goes_to_somebody_and_a_season_gives_one_that_exists(client, db_session, ada):
    from services.portal.achievements import seed_achievements
    await seed_achievements(db_session)
    answer = await client.post("/api/portal/admin/debug/unlock-achievement", json={"user_id": 999_999, "achievement_id": "movie_buff_1"})
    assert answer.status_code == 404
    season = {"name": "Winter", "start_date": SOON, "end_date": LATER}
    assert (await client.post("/api/portal/events/seasonal", json={**season, "badge_id": "nothing"})).status_code == 404
    assert (await client.post("/api/portal/events/seasonal", json={**season, "badge_id": "movie_buff_1"})).status_code == 200


@pytest.mark.parametrize(("path", "body"), [
    ("/api/subtitles/profiles", {"name": "x" * 101}),
    ("/api/duplicates/ignored/add", {"keys": ["x" * 501]}),
    ("/api/duplicates/ignored/add", {"keys": ["x"], "titles": ["x" * 501]}),
    ("/api/notifications/history/add", {"entries": [{"event_type": "x" * 101}]}),
    ("/api/notifications/history/add", {"entries": [{"event_type": "added", "status": "x" * 21}]}),
], ids=["a profile", "a duplicate", "its title", "an event", "its result"])
async def test_a_text_longer_than_its_column_is_refused(client, ada, path, body):
    assert (await client.post(path, json=body)).status_code == 422


async def test_an_odd_title_keeps_its_line_in_the_histories(db_session):
    db_session.add(SubtitleDownload(
        emby_item_id="1", media_name="A" * 900, media_type="B" * 90, series_name="C" * 900, season=HUGE, episode=3, os_file_id=1,
        os_subtitle_id="D" * 90, file_name="E" * 900, language="F" * 90, destination="G" * 3000,
    ))
    db_session.add(NotificationLog(event_type="added", title="T" * 900, webhook_name="W" * 900))
    await db_session.commit()
    db_session.expire_all()
    kept = await db_session.scalar(select(SubtitleDownload))
    assert (len(kept.media_name), len(kept.language), kept.season, kept.episode) == (500, 10, None, 3)
    assert await db_session.scalar(select(func.length(NotificationLog.title))) == 500
