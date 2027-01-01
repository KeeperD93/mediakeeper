"""Whoever reported a title as adult hears once that it was reviewed, and nothing of the
others who did."""
from unittest.mock import AsyncMock, patch

import pytest

from constants.adult_marks import (
    ERR_MARK_ALREADY_REVIEWED,
    MARK_CONFIRMED,
    MARK_PENDING,
    MARK_REJECTED,
)
from constants.notifications import NOTIF_REPORT_HANDLED
from services.portal import adult_marks
from services.portal import notifications as notifs
from services.portal.adult_marks import confirm_title, decide_mark
from tests._adult_marks_helpers import add_mark, marks
from tests._detached_notices_helpers import told

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def members(make_user) -> list[int]:
    return [(await make_user(name, role="viewer")).id for name in ("alice", "bob")]


async def _readers(db) -> list[tuple[int, dict]]:
    return [(n.user_id, n.payload) for n in await told(db, NOTIF_REPORT_HANDLED)]


@pytest.mark.parametrize(("decided", "changed_to"), [
    (MARK_CONFIRMED, MARK_REJECTED), (MARK_REJECTED, MARK_CONFIRMED),
])
async def test_every_reporter_is_told_once_whatever_is_decided(
    db_session, admin_user, members, decided, changed_to,
):
    mark = await add_mark(
        db_session, 1, status=MARK_PENDING, reporters=(*members, admin_user.id),
    )
    mark_id, admin_id = mark.id, admin_user.id

    async def decide(status: str, expected: str) -> str | None:
        return await decide_mark(
            db_session, mark_id, status=status, expected=expected, admin_user_id=admin_id,
        )

    assert await decide(decided, MARK_PENDING) is None
    # The title they reported, and not a word of who else did, nor of what was decided.
    expected = [(user_id, {"title": "Test Movie"}) for user_id in members]
    assert await _readers(db_session) == expected

    # A second click, then a change of mind: neither answers their report again.
    assert await decide(decided, MARK_PENDING) == ERR_MARK_ALREADY_REVIEWED
    assert await decide(changed_to, decided) is None
    assert await _readers(db_session) == expected


async def test_an_admin_s_own_report_answers_the_ones_waiting(db_session, admin_user, members):
    alice, _ = members
    await add_mark(db_session, 1, status=MARK_PENDING, reporters=(alice,))
    detail = {"id": 2, "title": "Test Movie 2", "year": "2024", "poster": ""}

    with patch("services.portal.title_from_tmdb.get_media_detail", AsyncMock(return_value=detail)):
        for tmdb_id in (1, 2):  # the second one, nobody had reported
            await confirm_title(
                db_session, admin_user_id=admin_user.id, tmdb_id=tmdb_id, media_type="movie",
                may_overrule=True,
            )

    assert await _readers(db_session) == [(alice, {"title": "Test Movie"})]


async def test_a_title_is_reviewed_even_when_the_bell_breaks(
    db_session, admin_user, members, monkeypatch,
):
    mark = await add_mark(db_session, 1, status=MARK_PENDING, reporters=tuple(members))

    async def refuses(*_args, **_kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(notifs, "create_many", refuses)

    assert await decide_mark(
        db_session, mark.id, status=MARK_CONFIRMED, expected=MARK_PENDING,
        admin_user_id=admin_user.id,
    ) is None
    assert [m.status for m in await marks(db_session)] == [MARK_CONFIRMED]
