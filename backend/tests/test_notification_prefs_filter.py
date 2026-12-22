"""The gate between a producer and the bell.

A situation its reader turned off writes no row and sends nothing; a mandatory
one, and one the catalogue does not know, reach everyone regardless.
"""
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from constants.notifications import (
    NOTIF_ADMIN_MESSAGE,
    NOTIF_EVENT_INVITATION,
    NOTIF_REQUEST_AVAILABLE,
)
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from models.user import User
from services.portal import notification_prefs
from services.portal import notifications as notifs
from services.portal.notification_prefs import allows

UNKNOWN_KIND = "year_in_review_ready"


async def _bell_count(db, user_id: int) -> int:
    rows = await db.execute(
        select(func.count(MKNotification.id)).where(MKNotification.user_id == user_id)
    )
    return int(rows.scalar() or 0)


async def _refuses_to_be_read(_db, _user_ids):
    raise AssertionError("the stored choices were read")


@pytest.mark.asyncio
async def test_a_notification_that_breaks_undoes_itself_and_nothing_else(
    db_session, make_user, caplog
):
    alice = await make_user("alice")
    alice.is_active = False

    async with notifs.best_effort(db_session, NOTIF_EVENT_INVITATION):
        await notifs.create(db_session, alice.id, NOTIF_EVENT_INVITATION, {"title": "Test Movie night"})
        raise RuntimeError("synthetic failure")
    await db_session.commit()

    await db_session.refresh(alice)
    assert alice.is_active is False
    assert await _bell_count(db_session, alice.id) == 0
    assert "synthetic failure" in caplog.text


@pytest.mark.asyncio
async def test_a_refusal_of_the_caller_own_writes_is_not_swallowed(db_session, make_user):
    await make_user("alice")
    db_session.add(User(username="alice", hashed_password="x"))

    with pytest.raises(IntegrityError):
        async with notifs.best_effort(db_session, NOTIF_EVENT_INVITATION):
            pass


async def _choose(db, user_id: int, choices: dict) -> None:
    db.add(UserNotificationSettings(user_id=user_id, situations=choices))
    await db.commit()


@pytest.mark.asyncio
async def test_a_reader_who_chose_nothing_is_told_as_before(db_session, make_user):
    alice = await make_user("alice")

    written = await notifs.create(db_session, alice.id, NOTIF_REQUEST_AVAILABLE, {"title": "Test Movie"})
    await db_session.commit()

    assert written is not None
    assert await _bell_count(db_session, alice.id) == 1


@pytest.mark.asyncio
async def test_a_situation_turned_off_writes_no_row_and_sends_nothing(
    db_session, make_user, monkeypatch
):
    alice = await make_user("alice")
    await _choose(db_session, alice.id, {NOTIF_REQUEST_AVAILABLE: False})
    queued: list[str] = []
    monkeypatch.setattr(
        notifs, "queue_for_devices", lambda db, user_id, kind, payload: queued.append(kind)
    )

    written = await notifs.create(db_session, alice.id, NOTIF_REQUEST_AVAILABLE, {"title": "Test Movie"})
    await db_session.commit()

    assert written is None
    assert await _bell_count(db_session, alice.id) == 0
    assert queued == []


@pytest.mark.asyncio
async def test_another_situation_of_the_same_reader_still_arrives(db_session, make_user):
    alice = await make_user("alice")
    await _choose(db_session, alice.id, {NOTIF_REQUEST_AVAILABLE: False})

    await notifs.create(db_session, alice.id, NOTIF_EVENT_INVITATION, {"title": "Test Movie"})
    await db_session.commit()

    assert await _bell_count(db_session, alice.id) == 1


@pytest.mark.asyncio
async def test_a_message_from_the_administration_cannot_be_refused(
    db_session, make_user, monkeypatch
):
    alice = await make_user("alice")
    await _choose(db_session, alice.id, {NOTIF_ADMIN_MESSAGE: False})
    # Nobody's choices are read for a situation nobody can turn off: a reader
    # added before this short-circuit would cost a query per notification.
    monkeypatch.setattr(notification_prefs, "_choices_of", _refuses_to_be_read)

    written = await notifs.create(
        db_session, alice.id, NOTIF_ADMIN_MESSAGE, {"title": "Test", "body": "Test"}
    )
    await db_session.commit()

    assert written is not None
    assert await _bell_count(db_session, alice.id) == 1


@pytest.mark.asyncio
async def test_a_type_the_catalogue_does_not_know_still_reaches_the_bell(db_session, make_user):
    alice = await make_user("alice")
    await _choose(db_session, alice.id, {UNKNOWN_KIND: False})

    written = await notifs.create(db_session, alice.id, UNKNOWN_KIND, {})
    await db_session.commit()

    assert written is not None
    assert await _bell_count(db_session, alice.id) == 1


@pytest.mark.asyncio
async def test_a_group_leaves_out_only_those_who_said_no(db_session, make_user):
    alice = await make_user("alice")
    bob = await make_user("bob")
    await _choose(db_session, bob.id, {NOTIF_EVENT_INVITATION: False})

    written = await notifs.create_many(
        db_session, [alice.id, bob.id], NOTIF_EVENT_INVITATION, {"title": "Test Movie"}
    )
    await db_session.commit()

    assert written == 1
    assert await _bell_count(db_session, alice.id) == 1
    assert await _bell_count(db_session, bob.id) == 0


def test_a_stored_value_that_is_not_a_choice_falls_back_to_the_default():
    # Falsy on purpose: read as a boolean, each of these would silence a
    # situation its reader never turned off.
    for not_a_choice in (0, "", "false", [], None):
        assert allows(NOTIF_REQUEST_AVAILABLE, {NOTIF_REQUEST_AVAILABLE: not_a_choice}) is True
    assert allows(NOTIF_REQUEST_AVAILABLE, {NOTIF_REQUEST_AVAILABLE: False}) is False
    assert allows(NOTIF_REQUEST_AVAILABLE, None) is True
