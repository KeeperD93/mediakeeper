"""The admin queue of the titles reported as adult: what it shows, what a decision changes."""
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from sqlalchemy import delete, select
from sqlalchemy.dialects import postgresql

from constants.adult_marks import MARK_CONFIRMED, MARK_PENDING, MARK_REJECTED
from models.portal.audit import AdminAuditLog
from models.portal.request import MediaRequest
from models.user import User
from services.portal.adult_marks import decide_mark
from services.portal.adult_marks_cache import confirmed_marks
from tests._adult_marks_helpers import add_mark, marks, sign_in

pytestmark = pytest.mark.asyncio

URL = "/api/portal/admin/adult-marks"
DAY = datetime(2026, 1, 2, tzinfo=UTC)


def _decision(status: str, expected: str) -> dict:
    return {"status": status, "expected": expected}


async def _tab(client, status: str) -> list[dict]:
    answer = await client.get(URL, params={"status": status})
    assert answer.status_code == 200, answer.text
    return answer.json()["items"]


async def test_each_tab_holds_its_own_titles_latest_first(authed_client, db_session):
    older = await add_mark(db_session, 1, status=MARK_PENDING, created_at=DAY)
    newer = await add_mark(db_session, 2, status=MARK_PENDING, created_at=DAY.replace(day=3))
    confirmed = await add_mark(db_session, 3, status=MARK_CONFIRMED)
    rejected = await add_mark(db_session, 4, status=MARK_REJECTED)

    assert [m["id"] for m in await _tab(authed_client, "pending")] == [newer.id, older.id]
    assert [m["id"] for m in await _tab(authed_client, "confirmed")] == [confirmed.id]
    assert [m["id"] for m in await _tab(authed_client, "rejected")] == [rejected.id]
    assert [m["id"] for m in (await authed_client.get(URL)).json()["items"]] == [newer.id, older.id]


async def test_a_row_says_who_and_whether_the_title_is_already_requested(
    authed_client, db_session, make_user, admin_user,
):
    alice, bob = await make_user("alice", role="viewer"), await make_user("bob", role="viewer")
    await add_mark(
        db_session, 1, year=2024, status=MARK_CONFIRMED, created_at=DAY, reviewed_at=DAY,
        reporters=(alice.id, bob.id), reviewer_user_id=admin_user.id,
    )
    await add_mark(db_session, 1, "tv", status=MARK_CONFIRMED, reviewed_at=DAY.replace(day=1))
    await add_mark(db_session, 2, status=MARK_CONFIRMED, reviewed_at=DAY.replace(month=1, day=1))
    for tmdb_id, status in ((1, "pending"), (2, "rejected")):
        db_session.add(MediaRequest(
            tmdb_id=tmdb_id, media_type="movie", title="Test Movie", status=status, user_id=alice.id,
        ))
    await db_session.commit()

    film, *others = await _tab(authed_client, "confirmed")

    assert (film["title"], film["year"], film["media_type"]) == ("Test Movie", 2024, "movie")
    assert (film["reporters"], film["reviewer"], film["requested"]) == (["alice", "bob"], "admin", True)
    assert film["reviewed_at"].startswith("2026-01-02")
    # Neither the series with the same number nor a request already refused.
    assert [row["requested"] for row in others] == [False, False]


async def test_a_reporter_who_left_has_no_name_left(authed_client, db_session, make_user):
    alice = await make_user("alice", role="viewer")
    await add_mark(db_session, 1, status=MARK_PENDING, reporters=(alice.id,))
    await db_session.execute(delete(User).where(User.id == alice.id))
    await db_session.commit()

    (row,) = await _tab(authed_client, "pending")
    assert (row["tmdb_id"], row["reporters"]) == (1, [])


@pytest.mark.parametrize("before, after", [
    (MARK_PENDING, MARK_CONFIRMED),
    (MARK_PENDING, MARK_REJECTED),
    (MARK_REJECTED, MARK_CONFIRMED),
    (MARK_CONFIRMED, MARK_REJECTED),
])
async def test_every_decision_applies_at_once_and_leaves_a_trace(
    authed_client, db_session, admin_user, before, after,
):
    mark = await add_mark(db_session, 1, status=before)
    assert await confirmed_marks() == ({(1, "movie")} if before == MARK_CONFIRMED else set())

    answer = await authed_client.patch(f"{URL}/{mark.id}", json=_decision(after, before))

    assert (answer.status_code, answer.json()) == (200, {"status": after})
    assert await confirmed_marks() == ({(1, "movie")} if after == MARK_CONFIRMED else set())
    (row,) = await marks(db_session)
    assert (row.status, row.reviewer_user_id) == (after, admin_user.id)
    assert row.reviewed_at is not None
    (trace,) = (await db_session.execute(select(AdminAuditLog))).scalars().all()
    assert (trace.admin_user_id, trace.target_user_id, trace.action) == (admin_user.id, None, f"adult_mark.{after}")
    assert trace.payload == {"tmdb_id": 1, "media_type": "movie", "title": "Test Movie", "from": before}


@pytest.mark.parametrize("wanted", [MARK_CONFIRMED, MARK_REJECTED])
@pytest.mark.parametrize("now", [MARK_CONFIRMED, MARK_REJECTED])
async def test_the_second_of_two_admins_does_not_undo_the_first(authed_client, db_session, now, wanted):
    """Both saw the title waiting; the first decision stands, the second is told."""
    mark = await add_mark(db_session, 1, status=now)

    answer = await authed_client.patch(f"{URL}/{mark.id}", json=_decision(wanted, MARK_PENDING))

    assert (answer.status_code, answer.json()["detail"]) == (409, "adult_mark_already_reviewed")
    assert [m.status for m in await marks(db_session)] == [now]
    assert (await db_session.execute(select(AdminAuditLog))).first() is None


async def test_a_decision_locks_the_row_it_reads(db_session, admin_user):
    """On PostgreSQL the second of two simultaneous decisions waits, then reads the first."""
    mark = await add_mark(db_session, 1, status=MARK_PENDING)
    real, statements = db_session.execute, []

    async def spying(statement, *args, **kwargs):
        statements.append(str(statement.compile(dialect=postgresql.dialect())))
        return await real(statement, *args, **kwargs)

    with patch.object(db_session, "execute", new=spying):
        await decide_mark(
            db_session, mark.id, status=MARK_CONFIRMED, expected=MARK_PENDING, admin_user_id=admin_user.id,
        )

    assert statements[0].rstrip().endswith("FOR UPDATE")


async def test_an_unknown_title_is_not_found(authed_client):
    answer = await authed_client.patch(f"{URL}/999", json=_decision(MARK_CONFIRMED, MARK_PENDING))

    assert (answer.status_code, answer.json()["detail"]) == (404, "adult_mark_not_found")


@pytest.mark.parametrize("path, body", [
    ("1", {"status": "confirmed"}),
    ("1", {"status": "pending", "expected": "confirmed"}),
    ("1", {"status": "confirmed", "expected": "deleted"}),
    ("1", {"status": "confirmed", "expected": "pending", "title": "Another title"}),
    (str(2**31), {"status": "confirmed", "expected": "pending"}),
])
async def test_a_decision_only_says_the_state_seen_and_the_state_wanted(authed_client, path, body):
    assert (await authed_client.patch(f"{URL}/{path}", json=body)).status_code == 422


async def test_the_bell_counts_what_waits(authed_client, db_session):
    empty = (await authed_client.get(f"{URL}/pending")).json()
    await add_mark(db_session, 1, status=MARK_PENDING, created_at=DAY)
    latest = await add_mark(db_session, 2, status=MARK_PENDING, created_at=DAY.replace(day=3))
    await add_mark(db_session, 3, status=MARK_CONFIRMED)
    await add_mark(db_session, 4, status=MARK_REJECTED)

    waiting = (await authed_client.get(f"{URL}/pending")).json()

    assert empty == {"count": 0, "latest_id": None, "latest_at": None}
    assert (waiting["count"], waiting["latest_id"]) == (2, latest.id)
    assert waiting["latest_at"].startswith("2026-01-03")


@pytest.mark.parametrize("role", [None, "viewer", "moderator", "admin"])
async def test_a_portal_session_opens_none_of_it(client, db_session, make_user, role):
    """The names of who reported live here: only the backoffice session reads them."""
    mark = await add_mark(db_session, 1, status=MARK_PENDING)
    if role:
        await make_user("carol", role=role)
        sign_in(client, "carol")

    answers = [
        await client.get(URL),
        await client.get(f"{URL}/pending"),
        await client.patch(f"{URL}/{mark.id}", json=_decision(MARK_CONFIRMED, MARK_PENDING)),
    ]

    assert [a.status_code for a in answers] == [401, 401, 401]
    assert [m.status for m in await marks(db_session)] == [MARK_PENDING]
