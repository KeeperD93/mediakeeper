"""Who hears about what: never an account closed since, neither on its bell nor on its
phone, and of the backoffice only those who can open it."""
from datetime import UTC, datetime

import pytest

from constants.notifications import (
    NOTIF_DISPLAY_NAME_RESET,
    NOTIF_PASSWORD_CHANGED,
    NOTIF_REPORT_HANDLED,
)
from core.security import EXTERNAL_AUTH_PASSWORD_SENTINEL, hash_password
from models.portal.push_subscription import PushSubscription
from services.portal.admin_users_security import (
    reset_display_name,
    reset_local_password,
)
from services.portal.notification_audience import backoffice_admins, portal_members
from services.portal.push._store import ready_devices
from services.portal.report_notifications import (
    tell_adult_report_handled,
    tell_chat_reports_handled,
    tell_feedback_handled,
)
from tests._adult_marks_helpers import add_mark
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import make_portal_user


@pytest.fixture
async def closed(db_session):
    """An account an administrator switched off, its phone still subscribed."""
    user, profile = await make_portal_user(db_session, username="alice", emby_user_id=None)
    db_session.add(PushSubscription(
        user_id=user.id, endpoint="https://push.example.invalid/a", p256dh="k", auth="a",
    ))
    user.is_active = profile.account_active = False
    profile.source, profile.deleted_at = "local", datetime.now(UTC)
    await db_session.commit()
    return user, profile


@pytest.mark.asyncio
async def test_a_closed_account_hears_nothing_more(db_session, admin_user, closed):
    user, profile = closed

    await tell_feedback_handled(db_session, user.id, "Test report")
    await tell_chat_reports_handled(db_session, [user.id], handled_by=admin_user.id)
    mark = await add_mark(db_session, 1, reporters=(user.id,))
    await tell_adult_report_handled(db_session, mark, handled_by=admin_user.id)
    assert (await reset_display_name(db_session, profile, admin_user_id=admin_user.id))["ok"]
    assert (await reset_local_password(db_session, profile, user, admin_user_id=admin_user.id))["ok"]

    for kind in (NOTIF_REPORT_HANDLED, NOTIF_DISPLAY_NAME_RESET, NOTIF_PASSWORD_CHANGED):
        assert await told(db_session, kind) == []
    assert await portal_members(db_session) == []
    # Whatever is still written for it one day, its phone stays quiet.
    assert await ready_devices(db_session, [user.id]) == {}


@pytest.mark.asyncio
async def test_the_backoffice_is_listed_and_opened_with_a_password_of_its_own(
    db_session, monkeypatch
):
    monkeypatch.setenv("MK_ADMIN_USERS", "owner,imported")
    owner, _ = await make_portal_user(db_session, username="owner", role="admin")
    # Listed, but its only password is the media server's: the door stays shut.
    imported, _ = await make_portal_user(db_session, username="imported", role="admin")
    imported.hashed_password = hash_password(EXTERNAL_AUTH_PASSWORD_SENTINEL)
    await make_portal_user(db_session, username="helper", role="admin")
    await db_session.commit()

    assert await backoffice_admins(db_session) == [owner.id]
