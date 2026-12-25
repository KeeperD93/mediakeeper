"""The news tab of the administration: the polls it lists, and the texts it takes out."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from models.portal.audit import AdminAuditLog
from models.portal.poll import PollAnswer
from models.portal.profile import UserProfile
from tests._polls_helpers import (
    POLLS,
    add_poll,
    answered,
    bundle,
    ended,
    key_of,
    signed_in,
)
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio
OVER = {"ends_in": timedelta(days=-60)}


@pytest.fixture
async def people(client, db_session) -> dict[str, int]:
    roles = {"alice": "viewer", "bob": "viewer", "carol": "viewer", "momo": "moderator", "ada": "admin"}
    return {name: (await make_portal_user(db_session, username=name, role=role))[0].id for name, role in roles.items()}


async def _managed(client, **query) -> dict:
    answer = await signed_in(client, "ada").get(f"{POLLS}/admin", params=query)
    assert answer.status_code == 200
    return answer.json()


async def _remove(client, poll_id: int, text: str, name: str = "ada") -> int:
    return (await signed_in(client, name).post(f"{POLLS}/{poll_id}/answers/remove", json={"text": text})).status_code


async def test_only_an_administrator_lists_the_polls_and_removes_a_text(client, db_session, people):
    poll_id = await add_poll(db_session, options=[], free_text=True)
    await answered(client, "alice", poll_id, [0], text="A western")
    for name in ("alice", "momo"):
        assert (await signed_in(client, name).get(f"{POLLS}/admin")).status_code == 403
        assert await _remove(client, poll_id, "A western", name) == 403
    assert await bundle(db_session, poll_id) == [{"picks": [0], "text": "A western"}]


async def test_an_administrator_sees_every_poll_the_open_ones_apart(client, db_session, people):
    past = [await add_poll(db_session, question=f"Over {n}", audience="moderators", **OVER) for n in range(5)]
    hidden = {"anonymous": False, "results_visible": False, "result_days": None}
    asked = await add_poll(db_session, audience="moderators", **hidden)
    await answered(client, "momo", asked, [1], key=None)
    fresh = await add_poll(db_session, question="Fresh")

    first = await _managed(client, limit=3)
    assert [(poll["id"], poll["votes"], poll["shows_names"], poll["can_be_corrected"]) for poll in first["open"]] == [
        (fresh, [0, 0], False, True), (asked, [0, 1], True, False),
    ]
    assert (first["open"][1]["audience"], first["open"][1]["result_days"]) == ("moderators", None)
    assert ([poll["id"] for poll in first["items"]], first["total"]) == (past[:1:-1], 5)
    last = await _managed(client, limit=3, cursor=first["next_cursor"])
    assert (last["open"], [poll["id"] for poll in last["items"]], last["has_more"]) == ([], past[1::-1], False)
    assert not any(poll["can_be_corrected"] for poll in first["items"])


async def test_the_form_knows_how_many_accounts_each_choice_asks(client, db_session, people):
    closed = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == people["carol"]))
    closed.account_active = False
    await db_session.commit()
    assert (await _managed(client))["audiences"] == {"everyone": 4, "staff": 2, "admins": 1, "moderators": 1}


@pytest.mark.parametrize("anonymous", [True, False])
@pytest.mark.parametrize("ends_in", [timedelta(days=1), timedelta(days=-1)])
async def test_a_removed_text_takes_the_same_ones_with_it_and_leaves_the_rest(client, db_session, people, anonymous, ends_in):
    key = {} if anonymous else {"key": None}
    poll_id = await add_poll(db_session, free_text=True, multiple=True, anonymous=anonymous)
    await answered(client, "alice", poll_id, [0, 2], text="Rude", **key)
    await answered(client, "bob", poll_id, [2], text="Rude", **key)
    await answered(client, "carol", poll_id, [1, 2], text="A western", **key)
    [poll] = (await _managed(client))["open"]
    assert poll["votes"] == [1, 1, 3]
    if ends_in < timedelta(0):
        assert (await signed_in(client, "ada").post(f"{POLLS}/{poll_id}/close")).status_code == 200

    assert await _remove(client, poll_id, "Rude") == 200
    assert await _remove(client, poll_id, "Rude") == 404  # gone already, or changed since it was read
    managed = await _managed(client)
    [poll] = managed["open"] or managed["items"]
    assert (poll["votes"], poll["voters"]) == ([1, 1, 1], 2)

    trail = (await db_session.scalars(select(AdminAuditLog).where(AdminAuditLog.action == "poll.answer_removed"))).all()
    assert [(row.admin_user_id, row.target_user_id, row.payload) for row in trail] == [
        (people["ada"], None, {"poll_id": poll_id, "question": "Which movie?"}),
    ]


@pytest.mark.parametrize("anonymous", [True, False])
async def test_whoever_wrote_it_is_told_and_writes_again_without_being_paid_again(client, db_session, people, anonymous):
    key = {} if anonymous else {"key": None}
    poll_id = await add_poll(db_session, options=[], free_text=True, anonymous=anonymous)
    await answered(client, "bob", poll_id, [0], text="Rude", **key)
    await _remove(client, poll_id, "Rude")

    [poll] = (await signed_in(client, "bob").get(POLLS)).json()["items"]
    assert (poll["answered"], poll["answer"], poll["voters"]) == (True, None, 0)
    if anonymous:
        mine = await client.post(f"{POLLS}/{poll_id}/mine", json={"key": key_of("bob")})
        assert mine.json() == {"here": True, "answer": None}
    assert not (await _managed(client))["open"][0]["can_be_corrected"]  # they did answer
    assert await answered(client, "bob", poll_id, [0], text="Polite", **key) == (200, {"ok": True, "xp": 0})
    assert await ended(db_session, poll_id) == 1
    assert await db_session.scalar(select(UserProfile.xp).where(UserProfile.user_id == people["bob"])) == 100


async def test_a_member_who_never_wrote_it_keeps_their_row(client, db_session, people):
    poll_id = await add_poll(db_session, anonymous=False)
    await answered(client, "alice", poll_id, [0], key=None)
    assert await _remove(client, poll_id, "Rude") == 404
    assert (await db_session.scalars(select(PollAnswer.value))).all() == [{"picks": [0]}]
