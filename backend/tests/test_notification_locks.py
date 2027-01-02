"""What keeps a notification from going out twice when two processes, or two clicks,
do the same thing at once: a lock on PostgreSQL, and what was read before it read
again. SQLite has no such lock, so what is checked is that each is asked for."""
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import Select, event, update
from sqlalchemy.dialects import postgresql

from constants.db_locks import LOCK_SETTING
from constants.notifications import (
    NOTIF_ACCOUNT_EXPIRED,
    NOTIF_CHAT_MENTION,
    NOTIF_DISPLAY_NAME_RESET,
    NOTIF_MAINTENANCE_STARTED,
    NOTIF_REPORT_HANDLED,
)
from models.portal.chat import ChatMessage, ChatReport, ChatRoom
from models.portal.profile import UserProfile
from models.settings import Setting
from services.portal import admin_users_expiration, chat_mentions, maintenance
from services.portal.account_notifications import (
    tell_of_new_device,
    tell_of_refused_tries,
)
from services.portal.admin_users_security import reset_display_name
from services.portal.staff_notifications import (
    known_health_problems,
    tell_new_duplicates,
)
from services.security import record_success
from services.settings import set_setting
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import make_portal_user

# An account is locked but for its key, which every row that points at it shares: two
# messages of one author hold it already, and would each wait for the other to let go.
ACCOUNT = "users, its key shared"


@contextmanager
def locks_taken(db_session) -> Iterator[list[str]]:
    """The tables locked meanwhile, as PostgreSQL would be asked to."""
    tables: list[str] = []

    def note(_conn, statement, *_):
        if isinstance(statement, Select):
            sql = str(statement.compile(dialect=postgresql.dialect()))
            shared = ", its key shared" if "FOR NO KEY UPDATE" in sql else ""
            if shared or "FOR UPDATE" in sql:
                tables.extend(table.name + shared for table in statement.get_final_froms())

    engine = db_session.bind.sync_engine
    event.listen(engine, "before_execute", note)
    try:
        yield tables
    finally:
        event.remove(engine, "before_execute", note)


@pytest.fixture
async def alice(db_session, monkeypatch):
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,owner")

    async def disabled(*_args, **_kwargs):
        return {"ok": True}

    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", disabled)
    await make_portal_user(db_session, username="owner", role="admin")
    return await make_portal_user(db_session, username="alice", display_name="Alice")


@pytest.mark.asyncio
async def test_a_sign_in_waits_for_the_one_beside_it(db_session, alice):
    user, _ = alice
    attempt_id = await record_success(db_session, "198.51.100.1", "alice", "portal", "Firefox/1 Linux")

    with locks_taken(db_session) as locked:
        await tell_of_new_device(db_session, user.id, attempt_id)

    assert locked == [ACCOUNT]


@pytest.mark.asyncio
async def test_a_block_waits_for_the_one_beside_it(db_session, alice):
    with locks_taken(db_session) as locked:
        await tell_of_refused_tries(db_session, "alice")

    assert locked == [ACCOUNT]


@pytest.mark.asyncio
async def test_two_scans_at_once_wait_for_each_other(db_session, alice):
    with locks_taken(db_session) as locked:
        await tell_new_duplicates(db_session, [])
        await known_health_problems(db_session)

    assert locked == ["settings", "settings"]


@pytest.mark.asyncio
async def test_an_account_closes_once_and_is_read_again_before_it_does(db_session, alice):
    user, profile = alice
    profile.access_end_date = datetime.now(UTC) - timedelta(days=1)
    await db_session.commit()
    # The other process closed it since: this one still holds what it read before.
    await db_session.execute(
        update(UserProfile).values(account_active=False)
        .execution_options(synchronize_session=False)
    )
    await db_session.commit()
    assert profile.account_active is True

    with locks_taken(db_session) as locked:
        assert await admin_users_expiration.expire_profile_if_due(db_session, profile, user)

    assert locked == ["user_profiles", "user_profiles, its key shared", ACCOUNT]
    assert await told(db_session, NOTIF_ACCOUNT_EXPIRED) == []


@pytest.mark.asyncio
async def test_a_name_is_reset_once_and_read_again_before_it_is(db_session, alice, admin_user):
    _, profile = alice
    await db_session.execute(
        update(UserProfile).values(display_name_must_set=True)
        .execution_options(synchronize_session=False)
    )
    await db_session.commit()
    assert profile.display_name_must_set is False

    with locks_taken(db_session) as locked:
        await reset_display_name(db_session, profile, admin_user_id=admin_user.id)

    assert locked == ["user_profiles"]
    assert await told(db_session, NOTIF_DISPLAY_NAME_RESET) == []


@pytest.mark.asyncio
async def test_maintenance_is_turned_on_once_and_read_again_before_it_is(db_session, alice, monkeypatch):
    await set_setting(db_session, "maintenance.enabled", "false")
    held = await db_session.get(Setting, 1)
    await db_session.execute(
        update(Setting).values(value="true").execution_options(synchronize_session=False)
    )
    await db_session.commit()
    assert held.value == "false"

    locked = AsyncMock()
    monkeypatch.setattr("services.settings._kv.lock_until_commit", locked)
    await maintenance.update_maintenance_settings(db_session, enabled=True)

    assert [call.args[1] for call in locked.await_args_list] == [LOCK_SETTING]
    assert await told(db_session, NOTIF_MAINTENANCE_STARTED) == []


async def _message(db_session, author_id: int) -> ChatMessage:
    room = ChatRoom(type="lounge", name="lounge")
    db_session.add(room)
    await db_session.flush()
    message = ChatMessage(room_id=room.id, user_id=author_id, content="Alice ?")
    db_session.add(message)
    await db_session.commit()
    return message


@pytest.mark.asyncio
async def test_a_report_dismissed_twice_at_once_waits_for_itself(
    authed_client, db_session, alice
):
    user, _ = alice
    message = await _message(db_session, user.id)
    report = ChatReport(message_id=message.id, reporter_id=user.id, handled=False)
    db_session.add(report)
    await db_session.commit()

    with locks_taken(db_session) as locked:
        await authed_client.post(f"/api/portal/admin/requests/chat/reports/{report.id}/dismiss")

    assert locked == ["chat_reports"]
    assert len(await told(db_session, NOTIF_REPORT_HANDLED)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("may_read", [True, False], ids=["their-room", "a-room-closed-to-them"])
async def test_a_mention_asks_who_may_read_the_room_and_waits_for_its_author(
    db_session, alice, may_read
):
    writer, _ = await make_portal_user(db_session, username="writer")
    await db_session.execute(update(UserProfile).values(chat_enabled=True, can_chat=True))
    message = await _message(db_session, writer.id)
    asked = []

    async def access(_db, room_id, user_id):
        asked.append((room_id, user_id))
        return may_read

    with locks_taken(db_session) as locked:
        await chat_mentions.tell_the_named(db_session, message, may_read=access)

    assert asked == [(message.room_id, alice[0].id)]
    assert locked == ([ACCOUNT, "mk_notifications"] if may_read else [])
    assert len(await told(db_session, NOTIF_CHAT_MENTION)) == int(may_read)
