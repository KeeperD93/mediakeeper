"""The locks behind a report and a decision, by the queries PostgreSQL would run: the test
database has a single writer, so nothing else would notice one missing."""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.dialects import postgresql

from constants.adult_marks import MARK_CONFIRMED, MARK_PENDING
from services.portal import adult_marks
from services.portal.adult_marks import confirm_title, decide_mark, report_title
from tests._adult_marks_helpers import add_mark

pytestmark = pytest.mark.asyncio

TITLE = {"tmdb_id": 1, "media_type": "movie"}
LOCKED_ROW = "FOR UPDATE"
ONE_AT_A_TIME = "pg_advisory_xact_lock"


@pytest.fixture(autouse=True)
def tmdb():
    detail = {"id": 1, "title": "Test Movie", "year": "2024", "poster": ""}
    with patch("services.portal.title_from_tmdb.get_media_detail", AsyncMock(return_value=detail)):
        yield


@pytest.fixture
def queries(db_session, monkeypatch):
    """Everything asked of the database, written for PostgreSQL, which it pretends to be."""
    asked, real_execute, real_bind = [], db_session.execute, db_session.get_bind()

    class Postgres:
        dialect = postgresql.dialect()

    async def execute(statement, *args, **kwargs):
        query = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
        asked.append(query)
        if ONE_AT_A_TIME not in query:  # SQLite does not know it
            monkeypatch.setattr(db_session, "get_bind", lambda *_a, **_k: real_bind)
            try:
                return await real_execute(statement, *args, **kwargs)
            finally:
                monkeypatch.setattr(db_session, "get_bind", lambda *_a, **_k: Postgres)

    monkeypatch.setattr(db_session, "execute", execute)
    monkeypatch.setattr(db_session, "get_bind", lambda *_a, **_k: Postgres)
    return asked


def _first(queries: list[str], part: str) -> int:
    return next(i for i, query in enumerate(queries) if part in query)


async def test_a_member_s_reports_are_counted_one_at_a_time(db_session, make_user, queries):
    """Two at once could both read nine and make eleven."""
    user_id = (await make_user("alice", role="viewer")).id

    await report_title(db_session, user_id=user_id, **TITLE)

    assert _first(queries, ONE_AT_A_TIME) < _first(queries, "count(*)")


async def test_a_title_found_instead_of_inserted_is_locked(db_session, make_user, queries):
    """Or it could be decided between this look at it and the member's signature."""
    await add_mark(db_session, 1, status=MARK_PENDING)
    user_id = (await make_user("alice", role="viewer")).id
    del queries[:]

    await report_title(db_session, user_id=user_id, **TITLE)

    found = [q for q in queries if "FROM adult_marks WHERE" in q]
    assert [q.endswith(LOCKED_ROW) for q in found] == [False, True]  # the first look, then this one


async def test_an_admin_s_own_report_locks_the_title(db_session, make_user, queries):
    """Or it could overwrite the decision another admin is saving."""
    await add_mark(db_session, 1, status=MARK_PENDING)
    user_id = (await make_user("admin", role="admin")).id
    del queries[:]

    await confirm_title(db_session, admin_user_id=user_id, may_overrule=True, **TITLE)

    assert queries[0].endswith(LOCKED_ROW)


async def test_a_decision_locks_the_title(db_session, make_user, queries):
    """The second of two simultaneous decisions waits, then reads the first."""
    mark = await add_mark(db_session, 1, status=MARK_PENDING)
    user_id = (await make_user("admin", role="admin")).id
    del queries[:]

    await decide_mark(
        db_session, mark.id, status=MARK_CONFIRMED, expected=MARK_PENDING, admin_user_id=user_id,
    )

    assert queries[0].endswith(LOCKED_ROW)
