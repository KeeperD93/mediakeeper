"""A message of the cinema room reads the same for its author, the moment it is sent, as
for everybody at the next refresh: the public name, never the sign-in one, and the badge.
"""
from datetime import UTC, datetime

import pytest

from models.portal.event import InvitationStatus, MKEvent, MKEventInvitation
from services.portal._pseudo_words import generate_pseudo
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

LOGIN = "carol-sign-in"


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize(("role", "must_set", "badge"), [
    ("viewer", False, None),
    ("viewer", True, None),
    ("admin", True, "admin"),
])
async def test_a_message_sent_reads_as_the_list_serves_it(
    client, db_session, role, must_set, badge, lang,
):
    name = LOGIN if must_set else "Carol"
    carol, _ = await make_portal_user(
        db_session, username=LOGIN, display_name=name, must_set=must_set, role=role,
    )
    event = MKEvent(
        creator_user_id=carol.id, title="Movie Night", kind="private",
        tmdb_ids=[{"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie"}],
        scheduled_at=datetime.now(UTC),
    )
    db_session.add(event)
    await db_session.flush()
    db_session.add(MKEventInvitation(
        event_id=event.id, user_id=carol.id, status=InvitationStatus.ACCEPTED.value,
    ))
    await db_session.commit()
    client.cookies.set(PORTAL_COOKIE, portal_token(LOGIN))
    chat, reader = f"/api/portal/events/rooms/{event.id}/messages", {"x-mk-locale": lang}

    sent = await client.post(chat, json={"content": "Hello"}, headers=reader)
    listed = await client.get(chat, headers=reader)

    assert sent.status_code == 200, sent.text
    assert listed.json()["items"] == [sent.json()]
    assert sent.json()["username"] == (generate_pseudo(carol.id, lang) if must_set else "Carol")
    assert sent.json()["badge"] == badge
