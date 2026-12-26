"""What an anonymous answer leaves behind: nothing that says who answered what, or when.

Two worlds that only differ by who voted for what must leave the same database and the same log, while
the poll is open and once it is over. The dates are looked at apart (``test_poll_moments``).
"""
import logging
import re
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, event, select, text, update

from models.base import Base
from models.portal.event import MKNotification
from models.portal.poll import Poll
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.portal.xp import grant_xp, xp_for_level
from tests._polls_helpers import (
    POLLS,
    add_poll,
    answered,
    ended,
    key_of,
    signed_in,
)
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import POSTGRES

pytestmark = pytest.mark.asyncio

READERS = {"carol": "viewer", "momo": "moderator", "ada": "admin"}
# What the drawn keys make, and the numbers the database gives in turn.
_DRAWN = re.compile(r"\b[0-9a-f]{32}(?:[0-9a-f]{32})?\b")
_NUMBERS = {"id", "poll_id"}
# When the poll ends: the administrator chooses it, no answer moves it.
_END = re.compile(r'"ends_(?:at|local)":"[^"]+",')


async def _everything_stored(db_session) -> dict[str, list[str]]:
    """Every row of every table, without what the keys draw, the numbers and the times of writing."""
    stored = {}
    for table in Base.metadata.sorted_tables:
        rows = (await db_session.execute(select(table))).mappings().all()
        stored[table.name] = sorted(
            _DRAWN.sub("*", repr(sorted(
                (name, _sorted_bundle(value)) for name, value in row.items()
                if name not in _NUMBERS and not isinstance(value, datetime)
            ))) for row in rows
        )
    return {name: rows for name, rows in stored.items() if rows}


def _sorted_bundle(value):
    """A bundle comes in the order of its tags, which the keys draw."""
    if isinstance(value, list) and value and isinstance(value[0], dict) and "tag" in value[0]:
        return sorted(repr({key: part for key, part in ballot.items() if key != "tag"}) for ballot in value)
    return value


@pytest.fixture
def logged(caplog):
    """Everything the server writes, at its most talkative."""
    names = ("mediakeeper", "slowapi")
    for name in names:
        caplog.set_level(logging.DEBUG, logger=name)
    return lambda: [record.getMessage() for record in caplog.records if record.name.split(".")[0] in names]


async def _everything_told(client, poll_id: int) -> str:
    """Every reply about the poll, to each kind of reader."""
    told = []
    for name in READERS:
        signed_in(client, name)
        told += [(await client.get(POLLS)).text, (await client.get(f"{POLLS}/admin")).text]
        for pick in range(4):
            told.append((await client.get(f"{POLLS}/{poll_id}/answers", params={"pick": pick})).text)
    return _END.sub("", "\n".join(told)).replace(f'"id":{poll_id},', "")


async def _world(client, db_session, settings: dict, votes: dict[str, dict]) -> list[tuple[dict, str]]:
    """What is stored and what is told once everybody answered, then once the poll is over and paid."""
    for model in (Poll, XpLedger, MKNotification):
        await db_session.execute(delete(model))
    # A hundred more reach the next level, which the bell tells.
    await db_session.execute(update(UserProfile).values(xp=xp_for_level(2) - 100, level=1))
    await db_session.commit()
    poll_id = await add_poll(db_session, ends_at=datetime(2100, 1, 1, tzinfo=UTC), **settings)
    for name, vote in votes.items():
        assert (await answered(client, name, poll_id, **vote))[1] == {"ok": True, "xp": 0}
        await signed_in(client, name).post(f"{POLLS}/{poll_id}/mine", json={"key": key_of(name)})
    still_open = await _everything_stored(db_session), await _everything_told(client, poll_id)
    assert await ended(db_session, poll_id) == len(votes)
    return [still_open, (await _everything_stored(db_session), await _everything_told(client, poll_id))]


@pytest.mark.parametrize(("settings", "one", "other", "witness"), [
    ({}, {"picks": [0]}, {"picks": [1]}, "[1, 1]"),
    ({"options": [], "free_text": True}, {"picks": [0], "text": "A western"}, {"picks": [0], "text": "A silent one"}, "A western"),
    ({"free_text": True, "multiple": True}, {"picks": [0]}, {"picks": [1, 2], "text": "A western"}, "A western"),
])
async def test_two_opposite_votes_leave_the_same_database_the_same_replies_and_no_line_in_the_log(
    client, db_session, logged, caplog, settings, one, other, witness,
):
    for name in ("alice", "bob"):
        await make_portal_user(db_session, username=name)
    for name, role in READERS.items():
        await make_portal_user(db_session, username=name, role=role)
    caplog.clear()
    here = await _world(client, db_session, settings, {"alice": one, "bob": other})
    assert here == await _world(client, db_session, settings, {"bob": one, "alice": other})

    # The witnesses: the answers are in what is compared, and so is everything they wrote.
    [(stored, _), (stored_at_the_end, _)] = here
    assert "poll_answers" in stored and stored.keys().isdisjoint({"xp_ledger", "mk_notifications"})
    assert {"xp_ledger", "mk_notifications"} <= stored_at_the_end.keys() and "poll_answers" not in stored_at_the_end
    for _, told in here:
        assert witness.replace(" ", "") in told.replace(" ", "")
        assert [word for word in ("alice", "bob", "user_id", "tag", "proof", key_of("alice")) if word in told.lower()] == []
    assert logged() == []


async def test_the_log_would_be_seen(db_session, logged):
    """The witness of the test above: another gain writes who and what."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await grant_xp(db_session, alice.id, "request_created", "movie:1")
    assert any("granted" in line for line in logged())


async def test_the_row_of_a_member_is_written_once_and_whole(client, db_session):
    """Written bare then filled in, it would leave a first version behind it in the files of the base."""
    await make_portal_user(db_session, username="alice")
    poll_id, written = await add_poll(db_session), []

    def kept(_conn, _cursor, statement, *_rest) -> None:
        if "poll_answers" in statement and not statement.startswith("SELECT"):
            written.append(statement.split()[0])

    engine = db_session.bind.sync_engine
    event.listen(engine, "before_cursor_execute", kept)
    try:
        assert (await answered(client, "alice", poll_id, [0]))[0] == 200
    finally:
        event.remove(engine, "before_cursor_execute", kept)
    assert written == ["INSERT"]


async def test_a_change_of_mind_leaves_no_trace_next_to_the_name(client, db_session):
    alice, _ = await make_portal_user(db_session, username="alice")
    poll_id = await add_poll(db_session)

    async def the_row():
        return (await db_session.execute(text("SELECT id, poll_id, user_id, value, proof FROM poll_answers"))).all()

    await answered(client, "alice", poll_id, [0])
    before = await the_row()
    await answered(client, "alice", poll_id, [1])
    assert await the_row() == before


async def _broken(db_session) -> None:
    """From now on the database refuses whatever touches a poll."""
    if POSTGRES:
        await db_session.execute(text(
            "CREATE FUNCTION fail() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'simulated'; END $$ LANGUAGE plpgsql"
        ))
        await db_session.execute(text("CREATE TRIGGER broken BEFORE UPDATE ON polls FOR EACH ROW EXECUTE FUNCTION fail()"))
    else:
        await db_session.execute(text(
            "CREATE TRIGGER broken BEFORE UPDATE ON polls BEGIN SELECT RAISE(ABORT, 'simulated'); END"
        ))
    await db_session.commit()


async def test_a_failure_of_the_database_says_nothing_of_the_answer(client, db_session, logged):
    await make_portal_user(db_session, username="alice")
    poll_id = await add_poll(db_session, options=[], free_text=True)
    await _broken(db_session)

    assert await answered(client, "alice", poll_id, [0], text="My secret") == (500, {"detail": "poll_answer_failed"})
    [line] = logged()
    assert line.startswith("[POLLS] the database failed around an answer: ")
    assert "secret" not in line and "alice" not in line
    # Nothing was kept, nothing was paid: the same answer can be sent again.
    assert (await db_session.execute(text("SELECT count(*) FROM poll_answers"))).scalar() == 0
    assert (await db_session.execute(select(XpLedger.id))).all() == []


async def test_nor_does_one_around_a_text_taken_out(client, db_session, logged):
    for name, role in (("alice", "viewer"), ("ada", "admin")):
        await make_portal_user(db_session, username=name, role=role)
    poll_id = await add_poll(db_session, options=[], free_text=True)
    await answered(client, "alice", poll_id, [0], text="My secret")
    await _broken(db_session)

    said = await signed_in(client, "ada").post(f"{POLLS}/{poll_id}/answers/remove", json={"text": "My secret"})
    assert (said.status_code, said.json()) == (500, {"detail": "poll_answer_failed"})
    [line] = logged()
    assert line.startswith("[POLLS] ") and "secret" not in line


@pytest.mark.parametrize(("line", "kept"), [
    ("POST /api/portal/polls/7/answer", False), ("POST /api/portal/polls/7/mine", False),
    ("GET /api/portal/polls", False), ("GET /api/portal/polls?locale=fr", False),
    ("GET /api/portal/polls/7/answers?pick=0", False),
    ("POST /api/portal/polls/7/close", True), ("POST /api/portal/polls", True), ("GET /api/portal/polls/admin", True),
    ("POST /api/portal/news/read/7", True),
])
async def test_the_web_server_does_not_list_the_votes(line, kept):
    """uvicorn writes the address of the caller next to the path, and Docker the time. The list is read
    again as soon as somebody answered."""
    method, path = line.split(" ")
    log = logging.getLogger("uvicorn.access")
    record = log.makeRecord(log.name, logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("client:5000", method, path, "1.1", 200), None)
    assert bool(log.filter(record)) is kept
