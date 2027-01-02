"""A button pressed twice, or by two administrators at the same moment: taken once, and no change lost.

In-memory SQLite has one connection for everyone: the gestures of the same moment are tried on PostgreSQL.
"""
import json
from functools import partial

import pytest
from sqlalchemy import func, select

from api.alerts import mark_alert_seen
from api.duplicates import IgnoreRequest, add_ignored
from api.media._tags import TagsRequest, get_tags, save_tags
from api.portal.featured import (
    AddFeatured,
    UpdateFeatured,
    add_featured,
    update_featured,
)
from constants import db_locks
from models.ignored_duplicate import IgnoredDoublon
from models.notification_channels import NotificationChannel
from models.portal.chat import ChatMessage, ChatReport, ChatRoom
from models.portal.featured import FeaturedHero
from models.portal.help import HelpArticle
from models.seen_alert import SeenAlert
from models.settings import Setting
from models.watchlist_scans import WatchlistScan
from services import watchlist_tracking
from services.portal import help as help_service
from services.portal.admin_settings import update_portal_settings
from services.portal.chat import get_or_create_room, list_rooms
from services.portal.chat_reports import report_message
from services.portal.maintenance import update_maintenance_settings
from services.settings import (
    get_notification_channel,
    get_setting,
    get_watchlist_data,
    set_notification_channel,
    set_setting,
    set_settings_map,
    set_watchlist_data,
)
from services.stats_aggregator import exclusions, users_admin
from tests._at_once import at_once
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres

TIMES = 5


async def _count(db, model) -> int:
    return await db.scalar(select(func.count()).select_from(model))


@needs_postgres
async def test_an_alert_read_twice_at_once_is_read(db_session, admin_user):
    answers = await at_once(db_session, *[lambda db: mark_alert_seen("alert-1", db, admin_user)] * TIMES)
    assert all(answer["success"] for answer in answers)
    assert await _count(db_session, SeenAlert) == 1


async def test_an_alert_read_again_stays_read(db_session, admin_user):
    for _ in range(2):
        assert (await mark_alert_seen("alert-1", db_session, admin_user))["success"]
    assert await _count(db_session, SeenAlert) == 1


@pytest.fixture
async def message(db_session) -> tuple[int, int]:
    """A message, and who reports it."""
    author, _ = await make_portal_user(db_session, username="bob")
    reader, _ = await make_portal_user(db_session, username="alice")
    room = await get_or_create_room(db_session, "lounge", "lounge")
    said = ChatMessage(room_id=room.id, user_id=author.id, content="Hello")
    db_session.add(said)
    await db_session.commit()
    return said.id, reader.id


@needs_postgres
async def test_a_message_reported_twice_at_once_makes_one_report(db_session, message):
    answers = await at_once(db_session, *[lambda db: report_message(db, *message, "Rude")] * TIMES)
    assert [answer["success"] for answer in answers] == [True] * TIMES
    assert sum("report_id" in answer for answer in answers) == 1
    assert await _count(db_session, ChatReport) == 1


async def test_a_message_can_be_reported_again_once_handled(db_session, message):
    for _ in range(2):
        assert "report_id" in await report_message(db_session, *message)
        assert (await report_message(db_session, *message))["already_reported"]
        (await db_session.scalar(select(ChatReport).order_by(ChatReport.id.desc()).limit(1))).handled = True
        await db_session.commit()
    assert await _count(db_session, ChatReport) == 2


_FILM = {"tmdb_id": 11, "media_type": "movie", "title": "Test Movie", "sort_order": 4, "backdrop": None}


@needs_postgres
async def test_a_title_put_forward_twice_at_once_is_shown_once(db_session):
    admin = await make_portal_user(db_session, username="ada", role="admin")
    answers = await at_once(db_session, *[lambda db: add_featured(AddFeatured(**_FILM), admin, db)] * TIMES)
    assert len({answer["id"] for answer in answers}) == 1
    assert await _count(db_session, FeaturedHero) == 1


async def test_a_title_put_forward_again_keeps_its_place_and_shows_again(db_session):
    admin = await make_portal_user(db_session, username="ada", role="admin")
    ada = admin[0].id
    first = (await add_featured(AddFeatured(**_FILM), admin, db_session))["id"]
    await update_featured(first, UpdateFeatured(active=False, sort_order=1), admin, db_session)
    assert (await add_featured(AddFeatured(**_FILM), admin, db_session))["id"] == first
    series = await add_featured(AddFeatured(**_FILM | {"media_type": "tv"}), admin, db_session)
    db_session.expire_all()
    rows = (await db_session.scalars(select(FeaturedHero).order_by(FeaturedHero.id))).all()
    assert [(row.id, row.active, row.sort_order, row.added_by) for row in rows] == [
        (first, True, 1, ada), (series["id"], True, 4, ada),
    ]


@needs_postgres
async def test_duplicates_ignored_twice_at_once(db_session, admin_user):
    def ignore(*keys):
        return lambda db: add_ignored(IgnoreRequest(keys=list(keys), titles=["Test Movie"]), db, admin_user)

    answers = await at_once(db_session, *[ignore("a_2", "b_3"), ignore("b_3", "a_2")] * TIMES)
    assert sum(answer["added"] for answer in answers) == 2
    assert await _count(db_session, IgnoredDoublon) == 2


async def test_duplicates_ignored_with_fewer_titles_or_none(db_session, admin_user):
    assert (await add_ignored(IgnoreRequest(keys=[]), db_session, admin_user))["added"] == 0
    request = IgnoreRequest(keys=["b_2", "a_2", "b_2"], titles=["Test Movie"])
    assert (await add_ignored(request, db_session, admin_user))["added"] == 2
    assert (await add_ignored(request, db_session, admin_user))["added"] == 0
    assert (await db_session.scalars(select(IgnoredDoublon.ignored_at))).all().count(None) == 0


@needs_postgres
async def test_two_help_articles_of_one_title_at_once(db_session):
    async def write(db):
        await help_service.create_article(db, category="misc", title="Un article", body_html="<p>x</p>")
        await db.commit()

    await at_once(db_session, *[write] * 3)
    slugs = sorted(await db_session.scalars(select(HelpArticle.slug)))
    assert slugs == ["un-article", "un-article-2", "un-article-3"]


@needs_postgres
async def test_the_first_two_visits_at_once_make_one_lounge(db_session):
    answers = await at_once(db_session, *[list_rooms] * TIMES)
    assert {len(rooms) for rooms in answers} == {1}
    assert await _count(db_session, ChatRoom) == 1


async def test_a_chat_with_two_lounges_opens_the_oldest(db_session):
    db_session.add_all([ChatRoom(type="lounge", name="lounge"), ChatRoom(type="lounge", name="lounge")])
    await db_session.commit()
    oldest = await db_session.scalar(select(func.min(ChatRoom.id)))
    assert (await list_rooms(db_session))[0]["id"] == oldest


_FIRST_SAVES = {
    "a setting": (lambda db, n: set_setting(db, "logs.level", str(n)), Setting, lambda db: get_setting(db, "logs.level")),
    "a channel": (lambda db, n: set_notification_channel(db, "discord", str(n)), NotificationChannel, lambda db: get_notification_channel(db, "discord")),
    "a scan": (lambda db, n: set_watchlist_data(db, "scan", str(n)), WatchlistScan, lambda db: get_watchlist_data(db, "scan")),
    "the portal": (lambda db, n: update_portal_settings(db, {"portal.donation.url": str(n)}), Setting, None),
}


@needs_postgres
@pytest.mark.parametrize("kind", [*_FIRST_SAVES])
async def test_a_first_save_sent_twice_at_once_is_kept(db_session, kind):
    save, model, read = _FIRST_SAVES[kind]
    await at_once(db_session, *[partial(save, n=n) for n in range(TIMES)])
    assert await _count(db_session, model) == 1
    assert read is None or await read(db_session) in map(str, range(TIMES))


@needs_postgres
async def test_the_same_first_settings_sent_in_two_orders_do_not_wait_for_each_other(db_session):
    keys = [f"test.key{n}" for n in range(20)]
    await at_once(db_session, *[
        lambda db: set_settings_map(db, dict.fromkeys(keys, "1")), lambda db: set_settings_map(db, dict.fromkeys(reversed(keys), "2")),
    ] * 2)
    assert await _count(db_session, Setting) == len(keys)


@needs_postgres
async def test_a_maintenance_turned_on_twice_at_once_for_the_first_time_is_told_once(db_session, monkeypatch):
    told = []

    async def tell(_db, members, kind, **_):
        told.append(kind)

    monkeypatch.setattr("services.portal.notifications.create_many", tell)
    await at_once(db_session, *[lambda db: update_maintenance_settings(db, enabled=True, text_fr="Un instant")] * TIMES)
    assert len(told) == 1


_LISTS = {
    "episodes ignored": (
        lambda db, n: watchlist_tracking.add_ignored(db, [f"key-{n}"]), lambda db, n: watchlist_tracking.remove_ignored(db, [f"key-{n}"]),
        watchlist_tracking.get_ignored,
    ),
    "titles followed": (
        lambda db, n: watchlist_tracking.add_tracked(db, {"tmdb_id": n, "media_type": "tv"}),
        lambda db, n: watchlist_tracking.remove_tracked(db, n, "tv"), watchlist_tracking.get_tracked,
    ),
    "exclusions": (
        lambda db, n: exclusions.add_exclusion(db, "exact", f"Title {n}"), lambda db, n: exclusions.remove_exclusion(db, "exact", f"Title {n}"),
        exclusions.get_exclusions,
    ),
    "members hidden": (
        lambda db, n: users_admin.hide_user(db, f"emby-{n}"), lambda db, n: users_admin.unhide_user(db, f"emby-{n}"), users_admin._get_hidden_users,
    ),
    "tags": (lambda db, n: save_tags(TagsRequest(tags={f"file-{n}": "x"}), db, None), None, lambda db: get_tags(db, None)),
}


@needs_postgres
@pytest.mark.parametrize("kind", [*_LISTS])
async def test_no_change_of_a_list_made_at_once_is_lost(db_session, kind):
    add, remove, read = _LISTS[kind]
    await at_once(db_session, *[partial(add, n=n) for n in range(TIMES)])  # the list was empty, without a row
    assert len(await read(db_session)) == TIMES
    await at_once(db_session, *[partial(add, n=n) for n in range(TIMES, 2 * TIMES)])
    assert len(await read(db_session)) == 2 * TIMES
    if remove:
        await at_once(db_session, *[partial(remove, n=n) for n in range(TIMES)], partial(add, n=99))
        assert len(await read(db_session)) == TIMES + 1


async def test_what_is_read_is_what_another_session_has_just_saved(db_session):
    """The lock is of no use to a session that answers with the row it read before."""
    await set_setting(db_session, "stats.exclusions", json.dumps([]))
    await set_watchlist_data(db_session, "ignored", json.dumps([]))
    held = [await db_session.scalar(select(model)) for model in (Setting, WatchlistScan)]

    async def elsewhere(db):
        await exclusions.add_exclusion(db, "exact", "Test Movie")
        await set_watchlist_data(db, "ignored", json.dumps(["key"]))

    await at_once(db_session, elsewhere)
    assert len(await exclusions.get_exclusions(db_session)) == 1
    assert json.loads(await get_watchlist_data(db_session, "ignored")) == ["key"]
    assert all(held)


def test_each_lock_has_a_number_of_its_own():
    numbers = [value for name, value in vars(db_locks).items() if name.startswith("LOCK_")]
    assert len(numbers) == len(set(numbers))
