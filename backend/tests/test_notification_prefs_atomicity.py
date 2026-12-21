"""Two tabs of one account saving their notification choices at once."""
import pytest
from sqlalchemy import func, select

from constants.notifications import NOTIF_EVENT_INVITATION, NOTIF_REQUEST_AVAILABLE
from models.portal.notification_settings import UserNotificationSettings
from services.portal import notification_prefs as prefs
from tests._portal_profile_helpers import make_portal_user


async def _rows(db_session, user_id: int) -> int:
    return int(
        (
            await db_session.execute(
                select(func.count(UserNotificationSettings.id)).where(
                    UserNotificationSettings.user_id == user_id
                )
            )
        ).scalar()
        or 0
    )


@pytest.mark.asyncio
async def test_a_row_another_tab_created_first_is_taken_over_not_fought_over(db_session):
    """Force-exercise the IntegrityError → SAVEPOINT-rollback path.

    A real race: two tabs of the same account save at the same moment, both
    find no row, both insert. One wins, the other trips the unique index on
    the account. Reproduced single-process by pre-inserting the winner's row,
    choices and all, then saving from the loser.

    Without the SAVEPOINT the duplicate would propagate, or the next write
    would surface a PendingRollbackError.
    """
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", role="viewer"
    )
    db_session.add(
        UserNotificationSettings(
            user_id=user.id, situations={NOTIF_EVENT_INVITATION: False}
        )
    )
    await db_session.commit()

    await prefs.save_choices(db_session, user.id, {NOTIF_REQUEST_AVAILABLE: False})

    assert await _rows(db_session, user.id) == 1
    # The other tab's choice is still there: the loser wrote onto the row it
    # found, it did not start a blank one.
    stored = (
        await db_session.execute(
            select(UserNotificationSettings.situations).where(
                UserNotificationSettings.user_id == user.id
            )
        )
    ).scalar_one()
    assert stored == {
        NOTIF_EVENT_INVITATION: False,
        NOTIF_REQUEST_AVAILABLE: False,
    }

    # Sentinel: a session left mid-rollback would refuse this write.
    other, _ = await make_portal_user(
        db_session, username="bob", display_name="Bob", role="viewer"
    )
    db_session.add(UserNotificationSettings(user_id=other.id, situations={}))
    await db_session.commit()
    assert await _rows(db_session, other.id) == 1
