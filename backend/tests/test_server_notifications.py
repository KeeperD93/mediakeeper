"""Every member hears once about a news item that comes out, a new version of the
portal, and the portal going into maintenance; nobody hears about what is old."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from api.portal_changelog import has_release_notes as REAL_HAS_NOTES
from constants.notifications import (
    ANNOUNCED_VERSION_SETTING,
    NOTIF_MAINTENANCE_STARTED,
    NOTIF_NEWS_PUBLISHED,
    NOTIF_PORTAL_VERSION,
)
from models.portal.news import News
from models.portal.notification_settings import UserNotificationSettings
from services.portal import maintenance
from services.portal import notifications as notifs
from services.portal.news import create_news, update_news
from services.portal.server_notifications import (
    announce_live_news,
    announce_new_version,
)
from services.scheduler._handlers import _handler_portal_announcements
from services.settings import get_setting, set_setting
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token


@pytest.fixture(autouse=True)
def _every_version_has_its_notes(monkeypatch):
    """The versions here are made up; the test about the notes looks for itself."""
    monkeypatch.setattr("api.portal_changelog.has_release_notes", lambda _version: True)


@pytest.fixture
async def people(db_session):
    """An administrator, two members who can get in and two who cannot."""
    ids = {}
    for name, role in (("root-user", "admin"), ("alice", "viewer"), ("bob", "moderator")):
        user, _ = await make_portal_user(db_session, username=name, role=role)
        ids[name] = user.id
    waiting_user, waiting = await make_portal_user(db_session, username="carol")
    waiting.account_active = False
    closed, _ = await make_portal_user(db_session, username="dave")
    closed.is_active = False
    await db_session.commit()
    return ids


async def _publish(db, author_id: int, **dates) -> int:
    data = {"title": "Test news", "content": "Test content", **dates}
    return (await create_news(db, author_id, data))["id"]


def _in(hours: float) -> datetime:
    return datetime.now(UTC) + timedelta(hours=hours)


async def _readers(db, kind: str) -> list[int]:
    return [n.user_id for n in await told(db, kind)]


@pytest.mark.asyncio
async def test_a_news_item_is_told_once_to_everyone_but_its_author(db_session, people):
    news_id = await _publish(db_session, people["root-user"])
    edited_at = (await db_session.get(News, news_id)).updated_at

    assert await announce_live_news(db_session) == 1
    # The pass saved its own work: nothing left for a later rollback to undo.
    await db_session.rollback()
    assert await announce_live_news(db_session) == 0

    rows = await told(db_session, NOTIF_NEWS_PUBLISHED)
    assert [n.user_id for n in rows] == [people["alice"], people["bob"]]
    assert rows[0].payload == {"news_id": news_id, "title": "Test news"}
    stored = await db_session.scalar(
        select(News).where(News.id == news_id).execution_options(populate_existing=True)
    )
    assert stored.announced_at is not None
    assert stored.updated_at == edited_at


@pytest.mark.asyncio
async def test_a_news_item_planned_for_later_is_told_when_its_time_comes(db_session, people):
    news_id = await _publish(db_session, people["root-user"], start_at=_in(2))
    assert await announce_live_news(db_session) == 0

    await update_news(db_session, news_id, {"start_at": _in(-0.1)})
    assert await announce_live_news(db_session) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [{"title": "Edited"}, {"pinned": True}, {"start_at": None}],
    ids=["a-new-title", "pinned", "a-new-start"],
)
async def test_editing_a_news_item_already_out_tells_nobody_again(db_session, people, change):
    news_id = await _publish(db_session, people["root-user"], start_at=_in(-1))
    await announce_live_news(db_session)

    await update_news(db_session, news_id, change)

    assert await announce_live_news(db_session) == 0


@pytest.mark.asyncio
async def test_a_news_item_over_before_anyone_looked_is_told_to_nobody(db_session, people):
    await _publish(db_session, people["root-user"], start_at=_in(-3), end_at=_in(-1))

    assert await announce_live_news(db_session) == 0


@pytest.mark.asyncio
async def test_news_piled_up_make_one_line_that_counts_them(db_session, people):
    """As when the task is turned back on after weeks."""
    for _ in range(3):
        await _publish(db_session, people["root-user"])
    await _publish(db_session, people["bob"])

    assert await announce_live_news(db_session) == 4

    rows = {n.user_id: n.payload for n in await told(db_session, NOTIF_NEWS_PUBLISHED)}
    assert rows == {
        # Each without their own: one left is told by its title.
        people["root-user"]: {"news_id": 4, "title": "Test news"},
        people["alice"]: {"count": 4},
        people["bob"]: {"count": 3},
    }
    assert len(await told(db_session, NOTIF_NEWS_PUBLISHED)) == 3


@pytest.mark.asyncio
async def test_a_pass_that_breaks_leaves_the_news_to_the_next_one(db_session, people, monkeypatch):
    await _publish(db_session, people["root-user"])

    async def refuses(*_args, **_kwargs):
        raise RuntimeError("synthetic failure")

    with monkeypatch.context() as broken:
        broken.setattr(notifs, "create_many", refuses)
        with pytest.raises(RuntimeError):
            await announce_live_news(db_session)
    await db_session.rollback()

    assert await announce_live_news(db_session) == 1
    assert len(await told(db_session, NOTIF_NEWS_PUBLISHED)) == 2


@pytest.mark.asyncio
async def test_two_passes_at_once_wait_for_each_other(db_session, people, monkeypatch):
    seen = []
    scalars, scalar = db_session.scalars, db_session.scalar

    def spy_on(real):
        async def spy(statement, *args, **kwargs):
            seen.append(str(statement.compile(dialect=postgresql.dialect())))
            return await real(statement, *args, **kwargs)
        return spy

    monkeypatch.setattr(db_session, "scalars", spy_on(scalars))
    monkeypatch.setattr(db_session, "scalar", spy_on(scalar))
    await announce_live_news(db_session)
    await announce_new_version(db_session, "1.2.3")

    assert len(seen) == 2
    assert all("FOR UPDATE" in statement for statement in seen)


@pytest.mark.asyncio
async def test_a_new_instance_takes_its_version_as_known(db_session, people):
    assert await announce_new_version(db_session, "1.2.3") is False
    assert await announce_new_version(db_session, "1.2.3") is False

    assert await get_setting(db_session, ANNOUNCED_VERSION_SETTING) == "1.2.3"
    assert await told(db_session, NOTIF_PORTAL_VERSION) == []


@pytest.mark.asyncio
async def test_a_new_version_is_told_once_to_everyone(db_session, people):
    await set_setting(db_session, ANNOUNCED_VERSION_SETTING, "1.2.3-rc.9")

    assert await announce_new_version(db_session, "1.2.3-rc.10") is True
    await db_session.rollback()
    # Going back, then forward again, is no news.
    for version in ("1.2.3-rc.10", "1.2.3-rc.9", "1.2.3-rc.10"):
        assert await announce_new_version(db_session, version) is False

    rows = await told(db_session, NOTIF_PORTAL_VERSION)
    assert [n.user_id for n in rows] == list(people.values())
    assert rows[0].payload == {"version": "1.2.3-rc.10"}


@pytest.mark.asyncio
async def test_a_version_the_changelog_says_nothing_of_is_told_to_nobody(
    db_session, people, monkeypatch
):
    monkeypatch.setattr("api.portal_changelog._parse_changelog", lambda _lang: [{"version": "1.2.5"}])
    monkeypatch.setattr("api.portal_changelog.has_release_notes", REAL_HAS_NOTES)
    await set_setting(db_session, ANNOUNCED_VERSION_SETTING, "1.2.3")

    assert await announce_new_version(db_session, "1.2.4") is False
    await db_session.rollback()
    assert await get_setting(db_session, ANNOUNCED_VERSION_SETTING) == "1.2.4"
    assert await told(db_session, NOTIF_PORTAL_VERSION) == []

    assert await announce_new_version(db_session, "1.2.5") is True


@pytest.mark.asyncio
async def test_a_member_may_turn_the_versions_off_but_not_the_news(db_session, people):
    db_session.add(UserNotificationSettings(
        user_id=people["alice"],
        situations={NOTIF_PORTAL_VERSION: False, NOTIF_NEWS_PUBLISHED: False},
    ))
    await set_setting(db_session, ANNOUNCED_VERSION_SETTING, "1.2.3")
    await _publish(db_session, people["root-user"])

    await announce_new_version(db_session, "1.2.4")
    await announce_live_news(db_session)

    assert people["alice"] not in await _readers(db_session, NOTIF_PORTAL_VERSION)
    assert people["alice"] in await _readers(db_session, NOTIF_NEWS_PUBLISHED)


@pytest.mark.asyncio
async def test_turning_maintenance_on_tells_everyone_else_once(client, db_session, people):
    client.cookies.set(PORTAL_COOKIE, portal_token("root-user"))
    url = "/api/portal/admin/maintenance"

    for body in (
        {"text_fr": "Texte d'essai"},
        {"enabled": True, "text_fr": "Texte d'essai"},
        {"enabled": True, "text_fr": "Un autre texte"},
        {"text_en": "Another text"},
    ):
        assert (await client.patch(url, json=body)).status_code == 200

    assert await _readers(db_session, NOTIF_MAINTENANCE_STARTED) == [people["alice"], people["bob"]]

    for enabled in (False, True):
        await client.patch(url, json={"enabled": enabled})
    assert len(await told(db_session, NOTIF_MAINTENANCE_STARTED)) == 4


@pytest.mark.asyncio
async def test_maintenance_turns_on_even_when_the_bell_breaks(db_session, people, monkeypatch):
    async def refuses(*_args, **_kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(notifs, "create_many", refuses)

    result = await maintenance.update_maintenance_settings(db_session, enabled=True)

    assert result["enabled"] is True
    await db_session.rollback()
    assert await maintenance.is_maintenance_enabled(db_session) is True


@pytest.mark.asyncio
async def test_the_task_looks_for_all_that_falls_due(db_session, people):
    await _publish(db_session, people["root-user"])
    await set_setting(db_session, ANNOUNCED_VERSION_SETTING, "0.0.1")

    result = await _handler_portal_announcements(db_session)

    assert result == {"news": 1, "version": True, "endings": 0, "releases": 0, "polls": 0}
