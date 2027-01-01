"""A formatted news item through the routes: written, previewed, read by the members, announced."""
import re
from pathlib import Path

import pytest
from sqlalchemy import func, select

from constants.portal_content import NEWS_HTML_MAX_CHARS, NEWS_TEXT_MAX_CHARS
from models.portal.event import MKNotification
from models.portal.news import News
from services.portal.server_notifications import announce_live_news
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

SENT = '<h2>Hello</h2><p>A <strong>word</strong><img src="https://spy.test/a.gif"></p>'
SHOWN = "<h2>Hello</h2><p>A <strong>word</strong></p>"
STORED = "<h2>Hello</h2>\n\n<p>A <strong>word</strong></p>"
TOO_LONG = f"<p>{'a' * (NEWS_TEXT_MAX_CHARS + 1)}</p>"


async def _as(client, db_session, username: str, role: str) -> int:
    user, _ = await make_portal_user(db_session, username=username, role=role)
    client.cookies.set(PORTAL_COOKIE, portal_token(username))
    return user.id


async def _create(client, **changes) -> int:
    answer = await client.post("/api/portal/news", json={"title": "News", "content": SENT, **changes})
    assert answer.status_code == 200, answer.text
    return answer.json()["id"]


@pytest.mark.asyncio
async def test_members_read_the_filtered_formatting_wherever_it_shows(client, db_session):
    await _as(client, db_session, "alice", "admin")
    news_id = await _create(client)
    assert (await db_session.get(News, news_id)).content == STORED
    assert (await client.get("/api/portal/news/admin")).json()["items"][0]["content"] == SHOWN

    await _as(client, db_session, "bob", "viewer")
    assert (await client.get("/api/portal/news")).json()["items"][0]["content"] == SHOWN
    assert (await client.get("/api/portal/news/unread")).json()["items"][0]["content"] == SHOWN
    digest = (await client.get("/api/portal/daily-digest")).json()["digest"]
    assert digest["news"][0]["content"] == SHOWN


@pytest.mark.asyncio
async def test_an_item_saved_before_the_editor_reads_as_it_did(client, db_session):
    db_session.add(News(
        title="Old", content="Hello,\n\n- a < b\n- c & d", type="announcement", pinned=False,
        notify_discord=False,
    ))
    await db_session.commit()
    await _as(client, db_session, "bob", "viewer")

    [item] = (await client.get("/api/portal/news")).json()["items"]

    assert item["content"] == "<p>Hello,</p><p>- a &lt; b<br>- c &amp; d</p>"


@pytest.mark.asyncio
async def test_an_old_text_saved_untouched_stays_as_the_version_before_wrote_it(client, db_session):
    """Pinned from the new form, it would show its tags after a return to that version."""
    old = News(
        title="Old", content="Hello,\n\n- a < b\n- c & d", type="announcement", pinned=False,
        notify_discord=False,
    )
    db_session.add(old)
    await db_session.commit()
    await _as(client, db_session, "alice", "admin")
    [item] = (await client.get("/api/portal/news/admin")).json()["items"]

    for sent, stored in (
        (item["content"], "Hello,\n\n- a < b\n- c & d"), ("<p>New</p><p>text</p>", "<p>New</p>\n\n<p>text</p>"),
    ):
        answer = await client.put(
            f"/api/portal/news/{old.id}", json={"title": "Old", "content": sent, "pinned": True},
        )
        assert answer.status_code == 200
        await db_session.refresh(old)
        assert (old.pinned, old.content) == (True, stored)


@pytest.mark.asyncio
@pytest.mark.parametrize(("content", "code"), [
    (TOO_LONG, "content_too_long"), ("<p></p>", "content_required"),
])
async def test_a_refused_text_says_why_and_leaves_the_item_as_it_was(client, db_session, content, code):
    await _as(client, db_session, "alice", "admin")
    news_id = await _create(client)

    refused = [
        await client.post("/api/portal/news", json={"title": "Other", "content": content}),
        await client.put(f"/api/portal/news/{news_id}", json={"title": "Other", "content": content}),
        await client.post("/api/portal/news/preview", json={"content": content}),
    ]

    assert [(answer.status_code, answer.json()) for answer in refused] == [(400, {"detail": code})] * 3
    [item] = (await client.get("/api/portal/news/admin")).json()["items"]
    assert (item["title"], item["content"]) == ("News", SHOWN)


@pytest.mark.asyncio
async def test_a_text_too_heavy_is_refused_before_it_is_read(client, db_session):
    await _as(client, db_session, "alice", "admin")
    heavy = {"content": "<p>" + "a" * NEWS_HTML_MAX_CHARS}
    for answer in (
        await client.post("/api/portal/news", json={"title": "News", **heavy}),
        await client.post("/api/portal/news/preview", json=heavy),
    ):
        assert answer.status_code == 422


@pytest.mark.asyncio
async def test_the_preview_is_what_gets_published_and_stores_nothing(client, db_session):
    await _as(client, db_session, "alice", "admin")

    preview = await client.post("/api/portal/news/preview", json={"content": SENT})

    assert preview.json() == {"content": SHOWN}
    assert await db_session.scalar(select(func.count(News.id))) == 0
    await _create(client)
    assert (await client.get("/api/portal/news")).json()["items"][0]["content"] == SHOWN


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["viewer", "moderator"])
async def test_the_preview_is_for_administrators(client, db_session, role):
    await _as(client, db_session, "bob", role)
    answer = await client.post("/api/portal/news/preview", json={"content": SENT})
    assert answer.status_code == 403


@pytest.mark.asyncio
async def test_the_bell_and_the_phone_get_the_title_alone(client, db_session):
    await _as(client, db_session, "alice", "admin")
    bob = await _as(client, db_session, "bob", "viewer")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    news_id = await _create(client, title="<b>Happy</b> new year")

    assert await announce_live_news(db_session) == 1

    [told] = (await db_session.scalars(
        select(MKNotification.payload).where(MKNotification.user_id == bob)
    )).all()
    assert told == {"news_id": news_id, "title": "Happy new year"}


def test_the_form_knows_the_limits_of_the_server():
    constants = Path(__file__).resolve().parents[2] / "frontend/src/constants/dailyDigest.ts"
    held = dict(re.findall(r"(NEWS_\w+_MAX) = ([\d_]+)", constants.read_text(encoding="utf-8")))
    assert {name: int(value) for name, value in held.items()} == {
        "NEWS_TEXT_MAX": NEWS_TEXT_MAX_CHARS, "NEWS_HTML_MAX": NEWS_HTML_MAX_CHARS,
    }
