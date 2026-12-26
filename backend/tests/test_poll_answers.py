"""Answering a poll from the portal: one answer for each member, that they can change until the end."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from models.portal.poll import PollAnswer
from models.portal.profile import UserProfile
from services.portal import daily_digest_cache
from tests._polls_helpers import (
    NAMED,
    POLLS,
    add_poll,
    answered,
    bundle,
    key_of,
    signed_in,
)
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio
OK, PAID = (200, {"ok": True, "xp": 0}), (200, {"ok": True, "xp": 100})


@pytest.fixture
async def members(client, db_session) -> dict[str, int]:
    return {name: (await make_portal_user(db_session, username=name))[0].id for name in ("alice", "bob", "carol")}


@pytest.mark.parametrize("settings", [{}, NAMED])
async def test_an_answer_sent_again_or_changed_stays_one_answer_paid_once(client, db_session, members, settings):
    poll_id, sent = await add_poll(db_session, **settings), {"key": None} if settings else {}
    assert await answered(client, "alice", poll_id, [0], **sent) == (PAID if settings else OK)
    assert await answered(client, "alice", poll_id, [0], **sent) == OK  # the reply was lost on the way
    assert await answered(client, "alice", poll_id, [1], **sent) == OK
    kept = await db_session.scalars(select(PollAnswer.value)) if settings else await bundle(db_session, poll_id)
    assert list(kept) == [{"picks": [1]}]
    xp = await db_session.scalar(select(UserProfile.xp).where(UserProfile.user_id == members["alice"]))
    assert xp == (100 if settings else 0)


async def test_only_the_device_that_answered_reads_and_changes_an_anonymous_answer(client, db_session, members):
    poll_id = await add_poll(db_session)
    await answered(client, "alice", poll_id, [0])
    assert await answered(client, "alice", poll_id, [1], key="f" * 32) == (409, {"detail": "poll_answered_elsewhere"})

    async def mine(name: str, key: str) -> dict:
        return (await signed_in(client, name).post(f"{POLLS}/{poll_id}/mine", json={"key": key})).json()

    assert await mine("alice", key_of("alice")) == {"here": True, "answer": {"picks": [0]}}
    assert await mine("alice", "f" * 32) == {"here": False, "answer": None}
    assert await mine("bob", key_of("alice")) == {"here": False, "answer": None}


async def test_the_key_of_somebody_else_never_moves_their_answer(client, db_session, members):
    poll_id = await add_poll(db_session)
    await answered(client, "alice", poll_id, [0])
    assert await answered(client, "carol", poll_id, [1], key=key_of("alice")) == OK
    await answered(client, "bob", poll_id, [1])
    assert (await answered(client, "bob", poll_id, [0], key=key_of("alice")))[0] == 409
    assert sorted(ballot["picks"] for ballot in await bundle(db_session, poll_id)) == [[0], [1], [1]]


@pytest.mark.parametrize(("poll", "sent", "status", "code"), [
    ({}, {"picks": [2]}, 400, "poll_invalid_choice"),
    ({}, {"picks": [-1]}, 400, "poll_invalid_choice"),
    ({}, {"picks": [0, 1]}, 400, "poll_invalid_choice"),
    ({}, {"picks": [0], "text": "Hello"}, 400, "poll_invalid_choice"),
    ({}, {"picks": [0], "key": None}, 400, "poll_invalid_key"),
    ({"anonymous": False}, {"picks": [0]}, 400, "poll_invalid_key"),
    ({}, {"picks": [0], "revision": 0}, 409, "poll_changed"),
    ({"ends_in": timedelta(seconds=-1)}, {"picks": [0]}, 409, "poll_over"),
    ({"free_text": True}, {"picks": [2]}, 400, "poll_text_missing"),
    ({"options": [], "free_text": True}, {"picks": [0], "text": "\u200b \n<b></b>\u200d"}, 400, "poll_text_missing"),
    ({"options": [], "free_text": True}, {"picks": [1], "text": "Hello"}, 400, "poll_invalid_choice"),
])
async def test_an_answer_that_does_not_fit_changes_nothing(client, db_session, members, poll, sent, status, code):
    poll_id = await add_poll(db_session, **poll)
    assert await answered(client, "alice", poll_id, **sent) == (status, {"detail": code})
    assert await bundle(db_session, poll_id) == []
    assert (await db_session.scalars(select(PollAnswer.id))).all() == []


async def test_a_page_left_open_answers_for_nobody_else(client, db_session, members):
    """Bob signed in from another tab: what Alice was writing is not sent under his name."""
    poll_id = await add_poll(db_session, options=[], free_text=True, **NAMED)
    assert (await signed_in(client, "bob").get(POLLS)).json()["member"] == members["bob"]
    said = await answered(client, "bob", poll_id, [0], key=None, text="Of Alice", member=members["alice"])
    assert said == (409, {"detail": "poll_another_account"})
    assert (await db_session.scalars(select(PollAnswer.id))).all() == []


@pytest.mark.parametrize("sent", [
    {"picks": []}, {"picks": [0], "key": "A" * 32}, {"picks": [0], "key": "a" * 31}, {"picks": [0], "previous": [1]},
    {"picks": [0], "text": "a" * 501},
])
async def test_what_the_screen_never_sends_is_refused(client, db_session, members, sent):
    assert (await answered(client, "alice", await add_poll(db_session), **sent))[0] == 422


async def test_several_answers_and_one_to_write(client, db_session, members):
    poll_id = await add_poll(db_session, free_text=True, multiple=True)
    await answered(client, "alice", poll_id, [2, 0, 2], text="  A silent\t movie ")
    assert await bundle(db_session, poll_id) == [{"picks": [0, 2], "text": "A silent movie"}]


async def test_a_named_answer_is_kept_with_its_author(client, db_session, members):
    poll_id = await add_poll(db_session, anonymous=False)
    await answered(client, "alice", poll_id, [0], key=None)
    await answered(client, "alice", poll_id, [1], key=None)
    [row] = await db_session.scalars(select(PollAnswer))
    assert (row.user_id, row.value, row.proof) == (members["alice"], {"picks": [1]}, None)
    assert await bundle(db_session, poll_id) == []


async def test_a_removed_answer_can_be_given_again_without_being_paid_again(client, db_session, members):
    poll_id = await add_poll(db_session, **NAMED)
    db_session.add(PollAnswer(poll_id=poll_id, user_id=members["alice"]))
    await db_session.commit()
    assert await answered(client, "alice", poll_id, [0], key=None) == OK


@pytest.mark.parametrize(("audience", "answering"), [
    ("everyone", {"viewer", "moderator", "admin"}), ("staff", {"moderator", "admin"}),
    ("moderators", {"moderator"}), ("admins", {"admin"}),
])
async def test_only_those_a_poll_asks_can_answer_it(client, db_session, audience, answering):
    poll_id = await add_poll(db_session, audience=audience, **NAMED)
    assert (await client.post(f"{POLLS}/{poll_id}/answer", json={"member": 1, "revision": 1, "picks": [0]})).status_code == 401
    given = {}
    for role in ("viewer", "moderator", "admin"):
        await make_portal_user(db_session, username=role, role=role)
        given[role] = await answered(client, role, poll_id, [0], key=None)
    paid = PAID if audience == "everyone" else OK
    assert given == {role: paid if role in answering else (404, {"detail": "poll_not_found"}) for role in given}


@pytest.mark.parametrize(("audience", "status"), [("everyone", 200), ("staff", 404)])
async def test_only_those_a_poll_asks_read_their_answer_again(client, db_session, members, audience, status):
    poll_id = await add_poll(db_session, audience=audience)
    mine = await signed_in(client, "alice").post(f"{POLLS}/{poll_id}/mine", json={"key": "a" * 32})
    assert mine.status_code == status


@pytest.mark.parametrize(("sent", "kept"), [
    ("a\u0000b\u202ec", "abc"),
    ("\u2066a\u2067b\u2068c\u2069", "abc"),
    ("<img src=x onerror=alert(1)>Hello <b>you</b>", "Hello you"),
    ("one" + "\n" * 30 + "two\r\n \r\nthree", "one\ntwo\nthree"),
    ("see http://example.test/trap", "see http://example.test/trap"),
    ("under 2 h, so < 120 min", "under 2 h, so < 120 min"),
    ("\U0001f468\u200d\U0001f469\u200d\U0001f467", "\U0001f468\u200d\U0001f469\u200d\U0001f467"),
    ("a", "a"),
    ("?!", "?!"),
])
async def test_a_text_is_kept_as_plain_text(client, db_session, members, sent, kept):
    poll_id = await add_poll(db_session, options=[], free_text=True)
    assert await answered(client, "alice", poll_id, [0], text=sent) == OK
    assert await bundle(db_session, poll_id) == [{"picks": [0], "text": kept}]


async def test_half_a_character_is_refused(client, db_session, members):
    poll_id = await add_poll(db_session, options=[], free_text=True)
    body = json.dumps({"member": members["alice"], "revision": 1, "picks": [0], "key": key_of("alice"), "text": "a\ud800"})
    answer = await signed_in(client, "alice").post(
        f"{POLLS}/{poll_id}/answer", content=body, headers={"content-type": "application/json"},
    )
    assert answer.status_code == 422


async def test_a_poll_with_names_has_nothing_to_ask_with_a_key(client, db_session, members):
    poll_id = await add_poll(db_session, **NAMED)
    await answered(client, "alice", poll_id, [0], key=None)
    said = await signed_in(client, "alice").post(f"{POLLS}/{poll_id}/mine", json={"key": key_of("alice")})
    assert (said.status_code, said.json()) == (400, {"detail": "poll_invalid_key"})


async def test_the_digest_shows_the_level_an_answer_just_brought(client, db_session, members):
    for name in ("alice", "bob"):
        daily_digest_cache.put(members[name], "2026-01-01", "fr", {})
    await answered(client, "alice", await add_poll(db_session, **NAMED), [0], key=None)
    kept = {name: daily_digest_cache.get(members[name], "2026-01-01", "fr") for name in ("alice", "bob")}
    assert kept == {"alice": None, "bob": {}}


async def test_the_readings_of_a_member_are_limited_together_whatever_the_poll(client, db_session, members):
    polls = [await add_poll(db_session), await add_poll(db_session, question="Another?", options=[], free_text=True)]
    signed_in(client, "alice")

    async def read(n: int) -> int:
        url = f"{POLLS}/{polls[n % 2]}"
        if n % 3:
            return (await client.get(f"{url}/answers", params={"pick": 0})).status_code
        return (await client.post(f"{url}/mine", json={"key": key_of("alice")})).status_code

    said = [await read(n) for n in range(61)]
    assert (set(said[:60]), said[60]) == ({200, 404}, 429)  # a choice of an anonymous poll does not unfold


async def test_the_limit_counts_the_member_and_not_the_poll(client, db_session, members):
    polls = [await add_poll(db_session), await add_poll(db_session, question="Another?")]
    said = [(await answered(client, "alice", polls[n % 2], [n % 2]))[0] for n in range(31)]
    assert (said[:30], said[30]) == ([200] * 30, 429)
    assert (await answered(client, "bob", polls[0], [0]))[0] == 200
