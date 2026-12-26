"""The polls of the daily digest: read at each call, and worth opening the window for."""
from datetime import timedelta

import pytest

from services.portal import daily_digest as digest
from tests._polls_helpers import NAMED, add_poll, answered, signed_in
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio
URL = "/api/portal/daily-digest"


@pytest.fixture(autouse=True)
def nothing_cached():
    digest.clear_cache()
    yield
    digest.clear_cache()


async def _read(client, name: str) -> dict:
    answer = await signed_in(client, name).get(URL)
    assert answer.status_code == 200
    return answer.json()["digest"]


async def test_a_poll_opens_the_window_of_whoever_it_asks_and_nobody_else(client, db_session):
    for name, role in (("alice", "viewer"), ("momo", "moderator")):
        await make_portal_user(db_session, username=name, role=role)
    before = await _read(client, "alice")
    assert (before["polls"], (await _read(client, "momo"))["polls"]) == ([], [])

    # Both digests are cached by now: the poll does not wait for the hour to end.
    poll_id = await add_poll(db_session, audience="moderators")
    asked = await _read(client, "momo")
    assert ([poll["id"] for poll in asked["polls"]], asked["empty"]) == ([poll_id], False)
    assert await _read(client, "alice") == before


async def test_an_answer_and_a_result_stay_in_the_window(client, db_session):
    await make_portal_user(db_session, username="alice")
    poll_id = await add_poll(db_session, **NAMED)
    await add_poll(db_session, question="Over?", ends_in=timedelta(days=-1))
    await answered(client, "alice", poll_id, [1], key=None)
    shown = await _read(client, "alice")
    assert [(poll["open"], poll["answered"], poll["votes"]) for poll in shown["polls"]] == [
        (True, True, [0, 1]), (False, False, [0, 0]),
    ]
    assert shown["empty"] is False


async def test_it_says_whose_it_is(client, db_session):
    """A page left open may not know yet that somebody else signed in from another tab."""
    ids = {name: (await make_portal_user(db_session, username=name))[0].id for name in ("alice", "bob")}
    assert {name: (await signed_in(client, name).get(URL)).json()["member"] for name in ids} == ids
