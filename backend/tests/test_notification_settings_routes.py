"""The two portal endpoints a member sets their notification choices with."""
import pytest
from sqlalchemy import select

from constants.notifications import (
    FAMILY_ORDER,
    FAMILY_STAFF,
    NOTIF_ADMIN_MESSAGE,
    NOTIF_CHAT_MESSAGE_REPORTED,
    NOTIF_DUPLICATE_FOUND,
    NOTIF_EVENT_INVITATION,
    NOTIF_EVENT_ROOM_OPEN,
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_REQUEST_SEASON_AVAILABLE,
    NOTIF_TICKET_CREATED,
)
from models.portal.notification_settings import UserNotificationSettings
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

URL = "/api/portal/notification-settings"


async def _sign_in(client, db_session, *, role: str = "viewer"):
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", role=role
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    return user


async def _stored(db_session, user_id: int) -> dict | None:
    row = (
        await db_session.execute(
            select(UserNotificationSettings).where(
                UserNotificationSettings.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    return None if row is None else (row.situations or {})


def _line(body: dict, kind: str) -> dict | None:
    for family in body["families"]:
        for situation in family["situations"]:
            if situation["kind"] == kind:
                return situation
    return None


@pytest.mark.asyncio
async def test_a_member_reads_their_lines_with_the_defaults(client, db_session):
    await _sign_in(client, db_session)

    r = await client.get(URL)

    assert r.status_code == 200, r.text
    body = r.json()
    # Every family but the team's, in the catalogue's own order: a family added
    # later belongs here without this test being rewritten, and one that holds
    # nothing but team lines would show up as a gap.
    assert [f["key"] for f in body["families"]] == [
        family for family in FAMILY_ORDER if family != FAMILY_STAFF
    ]
    assert _line(body, NOTIF_REQUEST_AVAILABLE) == {
        "kind": NOTIF_REQUEST_AVAILABLE,
        "enabled": True,
        "mandatory": False,
    }
    assert _line(body, NOTIF_ADMIN_MESSAGE)["mandatory"] is True
    # The team's own notifications are not a member's business.
    assert _line(body, NOTIF_TICKET_CREATED) is None


@pytest.mark.asyncio
async def test_a_line_sits_in_the_family_its_reader_looks_in(client, db_session):
    await _sign_in(client, db_session)

    families = {
        family["key"]: [line["kind"] for line in family["situations"]]
        for family in (await client.get(URL)).json()["families"]
    }

    # A season is news of a request, whatever the library had to do with it.
    assert NOTIF_REQUEST_SEASON_AVAILABLE in families["requests"]
    assert NOTIF_REQUEST_SEASON_AVAILABLE not in families["library"]
    assert NOTIF_EVENT_ROOM_OPEN in families["parties"]


@pytest.mark.asyncio
async def test_the_team_reads_its_own_lines_too(client, db_session):
    await _sign_in(client, db_session, role="admin")

    body = (await client.get(URL)).json()

    assert _line(body, NOTIF_TICKET_CREATED)["enabled"] is True
    assert _line(body, NOTIF_CHAT_MESSAGE_REPORTED)["enabled"] is True


@pytest.mark.asyncio
async def test_the_backoffice_lines_are_for_those_let_into_it(client, db_session, monkeypatch):
    await _sign_in(client, db_session, role="admin")
    choice = {"situations": {NOTIF_DUPLICATE_FOUND: False}}

    assert _line((await client.get(URL)).json(), NOTIF_DUPLICATE_FOUND) is None
    assert (await client.patch(URL, json=choice)).status_code == 400

    monkeypatch.setenv("MK_ADMIN_USERS", "alice")
    assert _line((await client.get(URL)).json(), NOTIF_DUPLICATE_FOUND)["enabled"] is True
    assert (await client.patch(URL, json=choice)).status_code == 200


@pytest.mark.asyncio
async def test_a_moderator_is_only_offered_what_a_moderator_receives(client, db_session):
    await _sign_in(client, db_session, role="moderator")

    body = (await client.get(URL)).json()

    team = next(f for f in body["families"] if f["key"] == FAMILY_STAFF)
    assert [line["kind"] for line in team["situations"]] == [NOTIF_CHAT_MESSAGE_REPORTED]
    r = await client.patch(URL, json={"situations": {NOTIF_TICKET_CREATED: False}})
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_a_choice_is_kept_and_read_back(client, db_session):
    user = await _sign_in(client, db_session)

    r = await client.patch(URL, json={"situations": {NOTIF_REQUEST_AVAILABLE: False}})

    assert r.status_code == 200, r.text
    assert _line(r.json(), NOTIF_REQUEST_AVAILABLE)["enabled"] is False
    assert _line((await client.get(URL)).json(), NOTIF_REQUEST_AVAILABLE)["enabled"] is False
    # Only the line they moved is kept, not agreement with every default.
    assert await _stored(db_session, user.id) == {NOTIF_REQUEST_AVAILABLE: False}


@pytest.mark.asyncio
async def test_a_member_may_go_down_the_whole_list_in_one_go(client, db_session):
    user = await _sign_in(client, db_session)
    lines = [
        line for family in (await client.get(URL)).json()["families"]
        for line in family["situations"] if not line["mandatory"]
    ]
    assert len(lines) > 20

    answers = [
        await client.patch(URL, json={"situations": {line["kind"]: not line["enabled"]}})
        for line in lines
    ]

    assert {answer.status_code for answer in answers} == {200}
    assert len(await _stored(db_session, user.id)) == len(lines)


@pytest.mark.asyncio
async def test_the_lines_the_body_leaves_out_keep_their_state(client, db_session):
    user = await _sign_in(client, db_session)

    await client.patch(URL, json={"situations": {NOTIF_REQUEST_AVAILABLE: False}})
    await client.patch(URL, json={"situations": {NOTIF_EVENT_INVITATION: False}})

    assert await _stored(db_session, user.id) == {
        NOTIF_REQUEST_AVAILABLE: False,
        NOTIF_EVENT_INVITATION: False,
    }


@pytest.mark.asyncio
async def test_a_line_put_back_on_its_default_stops_being_stored(client, db_session):
    user = await _sign_in(client, db_session)

    await client.patch(URL, json={"situations": {NOTIF_REQUEST_AVAILABLE: False}})
    await client.patch(URL, json={"situations": {NOTIF_REQUEST_AVAILABLE: True}})

    assert await _stored(db_session, user.id) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "named",
    [
        {NOTIF_ADMIN_MESSAGE: False},
        {"year_in_review_ready": False},
        {NOTIF_TICKET_CREATED: False},
        {NOTIF_REQUEST_AVAILABLE: False, NOTIF_ADMIN_MESSAGE: False},
    ],
    ids=["locked", "unknown", "not-their-role", "one-bad-among-good"],
)
async def test_a_line_a_member_may_not_set_is_refused_whole(client, db_session, named):
    user = await _sign_in(client, db_session)

    r = await client.patch(URL, json={"situations": named})

    assert r.status_code == 400
    assert r.json()["detail"] == "invalid_situation"
    assert await _stored(db_session, user.id) is None


@pytest.mark.asyncio
async def test_a_body_with_more_lines_than_the_catalogue_holds_is_refused(client, db_session):
    await _sign_in(client, db_session)

    r = await client.patch(URL, json={"situations": {f"kind_{i}": False for i in range(65)}})

    assert r.status_code == 422


@pytest.mark.asyncio
async def test_a_visitor_reads_nothing(client):
    assert (await client.get(URL)).status_code == 401
