"""Event invitations must honour profile visibility.

A private profile or the admin account can never be added as a guest — not
via the picker, the direct invite endpoint, nor a crafted create-event
``invitees`` payload. These tests pin the server-side enforcement so the
"private profile = not invitable" promise cannot silently regress.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from constants.notifications import NOTIF_EVENT_INVITATION
from models.portal.event import EventStatus, MKEvent, MKEventInvitation, MKNotification
from services.portal.mk_events_crud import create_event
from services.portal.mk_events_members import invite_user
from services.portal.mk_events_utils import MAX_PARTICIPANTS, is_invitable
from tests._portal_profile_helpers import make_portal_user

LOCALES = Path(__file__).resolve().parents[2] / "frontend/src/locales"


async def _make_event(db_session, creator_id: int) -> MKEvent:
    event = MKEvent(
        creator_user_id=creator_id,
        title="Movie Night",
        kind="private",
        tmdb_ids=[{"tmdb_id": 1, "media_type": "movie", "title": "Solo"}],
        scheduled_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        status=EventStatus.SCHEDULED.value,
        max_participants=MAX_PARTICIPANTS,
    )
    db_session.add(event)
    await db_session.commit()
    await db_session.refresh(event)
    return event


@pytest.mark.asyncio
async def test_is_invitable_matches_picker_visibility(db_session):
    pub, _ = await make_portal_user(db_session, username="inv-pub", role="viewer", is_public=True)
    priv, _ = await make_portal_user(db_session, username="inv-priv", role="viewer", is_public=False)
    adm, _ = await make_portal_user(db_session, username="inv-adm", role="admin", is_public=True)

    assert await is_invitable(db_session, pub.id) is True
    assert await is_invitable(db_session, priv.id) is False   # private
    assert await is_invitable(db_session, adm.id) is False     # admin
    assert await is_invitable(db_session, 999999) is False     # no such profile


@pytest.mark.asyncio
async def test_invite_user_refuses_private_and_admin(db_session):
    creator, _ = await make_portal_user(db_session, username="inv-creator", role="viewer", is_public=True)
    pub, _ = await make_portal_user(db_session, username="inv-guest-pub", role="viewer", is_public=True)
    priv, _ = await make_portal_user(db_session, username="inv-guest-priv", role="viewer", is_public=False)
    adm, _ = await make_portal_user(db_session, username="inv-guest-adm", role="admin", is_public=True)
    event = await _make_event(db_session, creator.id)

    assert await invite_user(db_session, event.id, creator.id, priv.id) == {"error": "not_invitable"}
    assert await invite_user(db_session, event.id, creator.id, adm.id) == {"error": "not_invitable"}
    assert (await invite_user(db_session, event.id, creator.id, pub.id)).get("ok") is True


@pytest.mark.asyncio
async def test_create_event_drops_non_invitable_invitees(db_session):
    creator, _ = await make_portal_user(db_session, username="ce-creator", role="viewer", is_public=True)
    pub, _ = await make_portal_user(db_session, username="ce-pub", role="viewer", is_public=True)
    priv, _ = await make_portal_user(db_session, username="ce-priv", role="viewer", is_public=False)

    result = await create_event(
        db_session, creator.id,
        title="Soiree", kind="private",
        tmdb_ids=[{"tmdb_id": 1, "media_type": "movie", "title": "Solo"}],
        scheduled_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        comment=None, invitees=[pub.id, priv.id], max_participants=10,
    )
    assert "error" not in result, result

    event = (await db_session.execute(
        select(MKEvent).where(MKEvent.creator_user_id == creator.id)
    )).scalar_one()
    invited = set((await db_session.execute(
        select(MKEventInvitation.user_id).where(MKEventInvitation.event_id == event.id)
    )).scalars().all())
    assert pub.id in invited
    assert priv.id not in invited   # private invitee dropped at creation


@pytest.mark.asyncio
async def test_a_public_event_is_announced_to_a_private_profile_too(db_session):
    creator, _ = await make_portal_user(db_session, username="pe-creator", role="viewer", is_public=True)
    priv, _ = await make_portal_user(db_session, username="pe-priv", role="viewer", is_public=False)

    await create_event(
        db_session, creator.id,
        title="Soiree", kind="public",
        tmdb_ids=[{"tmdb_id": 1, "media_type": "movie", "title": "Solo"}],
        scheduled_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        comment=None, invitees=[], max_participants=10,
    )

    told = await db_session.scalars(
        select(MKNotification.type).where(MKNotification.user_id == priv.id)
    )
    assert list(told) == [NOTIF_EVENT_INVITATION]


@pytest.mark.parametrize(("language", "private_event"), [("fr", "événements? privés?"), ("en", "private events?")])
def test_the_screens_promise_a_private_profile_no_more_than_that(language, private_event):
    portal = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["portal"]

    for screen in (portal["wizard"], portal["settings"]):
        assert re.search(rf"{private_event}\.( |$)", screen["visibility"]["privateHint"])


@pytest.mark.asyncio
async def test_a_public_event_is_not_announced_to_a_closed_account(db_session):
    """Switched off or deleted: nothing waits for them, on the bell or on a phone."""
    creator, _ = await make_portal_user(db_session, username="pc-creator")
    open_one, _ = await make_portal_user(db_session, username="pc-open")
    for name, deleted in (("pc-off", None), ("pc-deleted", datetime.now(timezone.utc))):
        user, profile = await make_portal_user(db_session, username=name)
        user.is_active = profile.account_active = False
        profile.deleted_at = deleted
    await db_session.commit()

    await create_event(
        db_session, creator.id,
        title="Test Night", kind="public",
        tmdb_ids=[{"tmdb_id": 1, "media_type": "movie", "title": "Solo"}],
        scheduled_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        comment=None, invitees=[], max_participants=10,
    )

    assert list(await db_session.scalars(select(MKNotification.user_id))) == [open_one.id]
