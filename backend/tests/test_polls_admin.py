"""Asking a poll, correcting it, closing it and deleting it, from the news tab of the administration."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from core.datetimes import assume_utc
from models.portal.audit import AdminAuditLog
from models.portal.poll import Poll, PollAnswer
from tests._polls_helpers import POLLS, add_poll, poll_body, signed_in, stored_poll
from tests._portal_profile_helpers import make_portal_user

CONTENT = {"question": "Which show?", "description": "For the summer.", "options": ["One", "Two", "Three"], "free_text": True, "multiple": True}


@pytest.fixture
async def admin(client, db_session):
    user, _ = await make_portal_user(db_session, username="ada", role="admin")
    signed_in(client, "ada")
    return user


async def _asked(client, **changes) -> tuple[int, str | None]:
    answer = await client.post(POLLS, json=poll_body(**changes))
    return answer.status_code, answer.json().get("detail")


async def _trail(db_session) -> list[tuple]:
    rows = await db_session.execute(select(AdminAuditLog).order_by(AdminAuditLog.id).execution_options(populate_existing=True))
    return [(row.action, row.admin_user_id, row.target_user_id, row.payload) for row in rows.scalars()]


@pytest.mark.parametrize("role", ["viewer", "moderator"])
async def test_only_an_administrator_runs_the_polls(client, db_session, role):
    await make_portal_user(db_session, username="alice", role=role)
    poll_id = await add_poll(db_session)
    calls = [
        ("POST", POLLS, poll_body()), ("PUT", f"{POLLS}/{poll_id}", CONTENT | {"revision": 1}),
        ("POST", f"{POLLS}/{poll_id}/close", None), ("DELETE", f"{POLLS}/{poll_id}", None),
    ]
    assert [(await client.request(method, url, json=body)).status_code for method, url, body in calls] == [401] * 4
    signed_in(client, "alice")
    assert [(await client.request(method, url, json=body)).status_code for method, url, body in calls] == [403] * 4
    poll = await stored_poll(db_session, poll_id)
    assert (poll.question, assume_utc(poll.ends_at) > datetime.now(UTC)) == ("Which movie?", True)


async def test_a_poll_is_open_as_soon_as_it_is_asked(client, db_session, admin):
    before = datetime.now(UTC)
    answer = await client.post(POLLS, json=poll_body(
        question="  Which\n<b>movie</b>\u202e ? ", description="One\r\n\r\n\r\nTwo", options=["Comedy", " Drama\t"], hours=12,
    ))
    assert answer.status_code == 200

    poll = await stored_poll(db_session, answer.json()["id"])
    assert (poll.author_id, poll.question, poll.description, poll.options) == (admin.id, "Which movie ?", "One\nTwo", ["Comedy", "Drama"])
    assert (poll.revision, poll.ballots, poll.announced_at, poll.result_days) == (1, [], None, 7)
    assert before + timedelta(hours=12) <= assume_utc(poll.ends_at) <= datetime.now(UTC) + timedelta(hours=12)
    assert await _trail(db_session) == [("poll.created", admin.id, None, {"poll_id": poll.id, "question": "Which movie ?"})]


async def test_a_poll_can_be_answered_in_writing_only(client, db_session, admin):
    answer = await client.post(POLLS, json=poll_body(options=[], free_text=True))
    assert (await stored_poll(db_session, answer.json()["id"])).options == []


@pytest.mark.parametrize(("changes", "code"), [
    ({"question": "\u200b \u202e"}, "poll_question_missing"),
    ({"options": ["Comedy"]}, "poll_invalid_options"),
    ({"options": ["Comedy", " comedy\u202e "]}, "poll_invalid_options"),
    ({"options": ["Com\u00e9die", "Come\u0301die"]}, "poll_invalid_options"),
    ({"options": ["Comedy", "<i></i>"]}, "poll_invalid_options"),
    ({"options": []}, "poll_invalid_options"),
    ({"options": [], "free_text": True, "multiple": True}, "poll_invalid_options"),
    ({"names_visible": True}, "poll_invalid_settings"),
    ({"anonymous": False, "names_visible": True, "results_visible": False, "result_days": None}, "poll_invalid_settings"),
    ({"results_visible": False}, "poll_invalid_settings"),
])
async def test_a_poll_that_makes_no_sense_is_refused(client, db_session, admin, changes, code):
    assert await _asked(client, **changes) == (400, code)
    assert await db_session.scalar(select(func.count(Poll.id))) == 0


@pytest.mark.parametrize("changes", [
    {"hours": 13}, {"result_days": 8}, {"audience": "friends"}, {"options": [str(n) for n in range(11)]},
    {"question": "a" * 201}, {"options": ["a" * 101, "b"]}, {"author_id": 1},
])
async def test_the_form_only_takes_what_it_offers(client, admin, changes):
    assert (await client.post(POLLS, json=poll_body(**changes))).status_code == 422


async def test_three_polls_at_most_are_open_and_never_twice_the_same(client, db_session, admin):
    assert await _asked(client) == (200, None)
    assert await _asked(client, question="which MOVIE?") == (409, "poll_already_open")
    assert await _asked(client, audience="staff") == (200, None)
    await add_poll(db_session, question="Over", ends_in=timedelta(seconds=-1))
    assert await _asked(client, question="A third one?") == (200, None)
    assert await _asked(client, question="A fourth one?") == (409, "poll_too_many_open")
    assert len(await _trail(db_session)) == 3


async def test_an_administrator_asks_twenty_times_a_minute_at_most(client, admin):
    said = [(await _asked(client, question=""))[0] for _ in range(21)]
    assert (said[:20], said[20]) == ([400] * 20, 429)


async def test_a_poll_nobody_answered_can_be_corrected(client, db_session, admin):
    poll_id = await add_poll(db_session, author_id=None)
    url = f"{POLLS}/{poll_id}"

    assert (await client.put(url, json=CONTENT | {"revision": 1})).json() == {"revision": 2}
    # Sent again, its answer lost on the way: nothing more happens, and nothing is refused.
    assert (await client.put(url, json=CONTENT | {"revision": 1})).json() == {"revision": 2}
    late = await client.put(url, json=CONTENT | {"question": "Read before?", "revision": 1})
    assert (late.status_code, late.json()["detail"]) == (409, "poll_changed")

    poll = await stored_poll(db_session, poll_id)
    assert {key: getattr(poll, key) for key in CONTENT} == CONTENT
    assert await _trail(db_session) == [("poll.corrected", admin.id, None, {"poll_id": poll_id, "question": "Which show?"})]


@pytest.mark.parametrize("change", [
    {"anonymous": False}, {"results_visible": False}, {"names_visible": True}, {"audience": "admins"}, {"hours": 12}, {"result_days": 1},
])
async def test_what_the_members_were_promised_never_changes(client, db_session, admin, change):
    poll_id = await add_poll(db_session)
    assert (await client.put(f"{POLLS}/{poll_id}", json=CONTENT | {"revision": 1} | change)).status_code == 422


async def test_a_poll_to_choose_from_does_not_become_one_to_write_in(client, db_session, admin):
    choose = await add_poll(db_session)
    write = await add_poll(db_session, question="Your favourite?", options=[], free_text=True)
    for poll_id, options in ((choose, []), (write, ["One", "Two"])):
        answer = await client.put(f"{POLLS}/{poll_id}", json=CONTENT | {"options": options, "multiple": False, "revision": 1})
        assert (answer.status_code, answer.json()["detail"]) == (400, "poll_invalid_options")


async def test_nothing_is_corrected_once_somebody_answered(client, db_session, admin):
    poll_id = await add_poll(db_session, anonymous=False)
    db_session.add(PollAnswer(poll_id=poll_id, user_id=admin.id))  # its answer was removed: they did answer
    await db_session.commit()

    refused = await client.put(f"{POLLS}/{poll_id}", json=CONTENT | {"revision": 1})
    assert (refused.status_code, refused.json()["detail"]) == (409, "poll_has_answers")
    assert (await stored_poll(db_session, poll_id)).question == "Which movie?"


async def test_a_closed_poll_never_opens_again(client, db_session, admin):
    poll_id = await add_poll(db_session)
    assert (await client.post(f"{POLLS}/{poll_id}/close")).status_code == 200
    closed_at = (await stored_poll(db_session, poll_id)).ends_at
    assert assume_utc(closed_at) <= datetime.now(UTC)

    assert (await client.post(f"{POLLS}/{poll_id}/close")).status_code == 200
    assert (await stored_poll(db_session, poll_id)).ends_at == closed_at  # the result is shown from there
    late = await client.put(f"{POLLS}/{poll_id}", json=CONTENT | {"revision": 1})
    assert (late.status_code, late.json()["detail"]) == (409, "poll_over")
    assert [action for action, *_ in await _trail(db_session)] == ["poll.closed"]


async def test_a_poll_leaves_with_its_answers(client, db_session, admin):
    poll_id = await add_poll(db_session, anonymous=False)
    db_session.add(PollAnswer(poll_id=poll_id, user_id=admin.id, value={"picks": [0]}))
    await db_session.commit()

    assert (await client.delete(f"{POLLS}/{poll_id}")).status_code == 200
    assert await db_session.scalar(select(func.count(PollAnswer.id))) == 0
    gone = [
        await client.delete(f"{POLLS}/{poll_id}"), await client.post(f"{POLLS}/{poll_id}/close"),
        await client.put(f"{POLLS}/{poll_id}", json=CONTENT | {"revision": 1}),
    ]
    assert [(answer.status_code, answer.json()["detail"]) for answer in gone] == [(404, "poll_not_found")] * 3
    assert await _trail(db_session) == [("poll.deleted", admin.id, None, {"poll_id": poll_id, "question": "Which movie?"})]
