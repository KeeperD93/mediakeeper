"""Reporting a title as adult: a member's report waits, an admin's own one is applied at once."""
import json
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from constants.adult_marks import (
    MARK_CONFIRMED,
    MARK_PENDING,
    MARK_REJECTED,
    MAX_PENDING_PER_MEMBER,
)
from models.portal.audit import AdminAuditLog
from services.portal import adult_marks
from services.portal.adult_marks import confirm_title, decide_mark, report_title
from services.portal.adult_marks_cache import confirmed_marks
from tests._adult_marks_helpers import REPORT_URL, add_mark, marks, reports, sign_in

pytestmark = pytest.mark.asyncio

FILM = {"tmdb_id": 1, "media_type": "movie"}


@pytest.fixture(autouse=True)
def tmdb():
    """TMDB knows every title asked for."""
    detail = {"id": 1, "title": "Test Movie", "year": "2024", "poster": "https://image.tmdb.org/t/p/w300/a.jpg"}
    with patch("services.portal.title_from_tmdb.get_media_detail", AsyncMock(return_value=detail)) as lookup:
        yield lookup


@pytest.fixture
async def alice(client, make_user):
    user = await make_user("alice", role="viewer")
    sign_in(client, "alice")
    return user


async def test_a_member_s_report_waits_and_hides_nothing(client, db_session, alice):
    answer = await client.post(REPORT_URL, json=FILM)

    assert (answer.status_code, answer.json()) == (200, {"status": "received"})
    (mark,) = await marks(db_session)
    assert (mark.tmdb_id, mark.media_type, mark.status) == (1, "movie", MARK_PENDING)
    assert (mark.title, mark.year, mark.poster_url) == (
        "Test Movie", 2024, "https://image.tmdb.org/t/p/w300/a.jpg",
    )
    assert (mark.reviewer_user_id, mark.reviewed_at) == (None, None)
    assert await reports(db_session) == [(1, "movie", alice.id)]
    assert await confirmed_marks(db_session) == frozenset()


async def test_reporting_twice_changes_nothing(client, db_session, alice):
    answers = [await client.post(REPORT_URL, json=FILM) for _ in range(2)]

    assert [a.json() for a in answers] == [{"status": "received"}] * 2
    assert len(await marks(db_session)) == 1
    assert await reports(db_session) == [(1, "movie", alice.id)]


@pytest.mark.parametrize("status", [MARK_REJECTED, MARK_CONFIRMED])
async def test_a_title_already_reviewed_does_not_come_back(client, db_session, alice, tmdb, status):
    await add_mark(db_session, 1, status=status)

    assert (await client.post(REPORT_URL, json=FILM)).json() == {"status": "already_reviewed"}
    (mark,) = await marks(db_session)
    assert mark.status == status
    assert await reports(db_session) == []
    tmdb.assert_not_awaited()


async def test_a_film_and_a_series_with_the_same_number_are_two_titles(client, db_session, alice):
    await client.post(REPORT_URL, json=FILM)
    await client.post(REPORT_URL, json={**FILM, "media_type": "tv"})

    assert [m.media_type for m in await marks(db_session)] == ["movie", "tv"]


async def test_ten_titles_at_most_wait_per_member(client, db_session, alice):
    for n in range(MAX_PENDING_PER_MEMBER):
        await add_mark(db_session, 100 + n, status=MARK_PENDING, reporters=(alice.id,))

    refused = await client.post(REPORT_URL, json={**FILM, "tmdb_id": 2})
    own = await client.post(REPORT_URL, json={**FILM, "tmdb_id": 100})

    assert (refused.status_code, refused.json()["detail"]) == (409, "too_many_pending_reports")
    assert own.json() == {"status": "received"}

    # A title reviewed leaves room for another.
    (first, *_) = await marks(db_session)
    first.status = MARK_REJECTED
    await db_session.commit()
    assert (await client.post(REPORT_URL, json={**FILM, "tmdb_id": 2})).status_code == 200


async def test_two_reports_at_once_make_one_row_and_two_signatures(db_session, make_user):
    """Bob's report is saved between Alice's look and her own insertion."""
    alice, bob = await make_user("alice", role="viewer"), await make_user("bob", role="viewer")
    alice_id, bob_id = alice.id, bob.id
    real_count = adult_marks._pending_count

    async def bob_reports_first(db, user_id):
        await add_mark(db_session, 1, status=MARK_PENDING, reporters=(bob_id,))
        return await real_count(db, user_id)

    with patch.object(adult_marks, "_pending_count", bob_reports_first):
        answer = await report_title(db_session, user_id=alice_id, tmdb_id=1, media_type="movie")

    assert answer == {"status": "received"}
    assert len(await marks(db_session)) == 1
    assert await reports(db_session) == [(1, "movie", bob_id), (1, "movie", alice_id)]


async def test_a_report_landing_just_after_a_rejection_does_not_reopen_it(db_session, make_user):
    alice_id = (await make_user("alice", role="viewer")).id

    async def rejected_meanwhile(_db, _user_id):
        await add_mark(db_session, 1, status=MARK_REJECTED)
        return 0

    with patch.object(adult_marks, "_pending_count", rejected_meanwhile):
        answer = await report_title(db_session, user_id=alice_id, tmdb_id=1, media_type="movie")

    assert answer == {"status": "already_reviewed"}
    assert [m.status for m in await marks(db_session)] == [MARK_REJECTED]


async def test_an_admin_s_own_report_hides_the_title_at_once(client, db_session, make_user):
    admin = await make_user("root", role="admin")
    sign_in(client, "root")
    assert await confirmed_marks(db_session) == frozenset()

    answer = await client.post(REPORT_URL, json=FILM)

    assert (answer.status_code, answer.json()) == (200, {"status": "confirmed"})
    (mark,) = await marks(db_session)
    assert (mark.status, mark.reviewer_user_id) == (MARK_CONFIRMED, admin.id)
    assert await reports(db_session) == [(1, "movie", admin.id)]
    assert mark.reviewed_at is not None
    assert await confirmed_marks(db_session) == {(1, "movie")}


@pytest.mark.parametrize("name, status", [
    ("admin", MARK_PENDING), ("admin", MARK_REJECTED), ("root", MARK_PENDING),
])
async def test_an_admin_s_report_settles_a_title_already_known(client, db_session, make_user, name, status):
    """``admin`` reaches the review screen; ``root`` is an admin of the portal only."""
    alice = await make_user("alice", role="viewer")
    await add_mark(db_session, 1, status=status, reporters=(alice.id,))
    admin = await make_user(name, role="admin")
    sign_in(client, name)

    assert (await client.post(REPORT_URL, json=FILM)).json() == {"status": "confirmed"}

    assert [m.status for m in await marks(db_session)] == [MARK_CONFIRMED]
    assert await reports(db_session) == [(1, "movie", alice.id), (1, "movie", admin.id)]


async def test_an_admin_of_the_portal_only_does_not_overrule_a_rejection(client, db_session, make_user):
    """They could not see it was rejected, nor take their own decision back."""
    await add_mark(db_session, 1, status=MARK_REJECTED)
    await make_user("root", role="admin")
    sign_in(client, "root")

    answer = await client.post(REPORT_URL, json=FILM)

    assert (answer.status_code, answer.json()) == (200, {"status": "already_reviewed"})
    assert [m.status for m in await marks(db_session)] == [MARK_REJECTED]
    assert await reports(db_session) == []
    assert (await db_session.execute(select(AdminAuditLog))).first() is None
    assert await confirmed_marks(db_session) == frozenset()


async def test_an_admin_can_hide_again_a_title_they_brought_back(client, db_session, make_user):
    admin = await make_user("admin", role="admin")
    sign_in(client, "admin")
    await client.post(REPORT_URL, json=FILM)
    (mark,) = await marks(db_session)
    await decide_mark(db_session, mark.id, status=MARK_REJECTED, expected=MARK_CONFIRMED, admin_user_id=admin.id)

    assert (await client.post(REPORT_URL, json=FILM)).json() == {"status": "confirmed"}
    assert await reports(db_session) == [(1, "movie", admin.id)]


@pytest.mark.parametrize("role", ["viewer", "moderator"])
async def test_nobody_but_an_admin_hides_a_title_by_reporting_it(client, db_session, make_user, role):
    await make_user("carol", role=role)
    sign_in(client, "carol")

    assert (await client.post(REPORT_URL, json=FILM)).json() == {"status": "received"}
    assert (await marks(db_session))[0].status == MARK_PENDING
    assert await confirmed_marks(db_session) == frozenset()


async def test_a_decision_is_written_to_the_admin_log_once(client, db_session, make_user):
    admin = await make_user("root", role="admin")
    sign_in(client, "root")
    for _ in range(2):
        await client.post(REPORT_URL, json=FILM)

    (entry,) = (await db_session.execute(select(AdminAuditLog))).scalars().all()
    assert (entry.admin_user_id, entry.target_user_id, entry.action) == (admin.id, None, "adult_mark.confirmed")
    assert entry.payload == {"tmdb_id": 1, "media_type": "movie", "title": "Test Movie", "from": "pending"}


async def test_the_memory_is_emptied_even_when_the_save_is_cut_short(db_session, make_user):
    admin_id = (await make_user("root", role="admin")).id
    # The first one only gives the connection back while TMDB answers.
    with patch.object(db_session, "commit", AsyncMock(side_effect=[None, ConnectionError("lost")])), \
         patch.object(adult_marks, "forget_confirmed_marks") as forget, \
         pytest.raises(ConnectionError):
        await confirm_title(
            db_session, admin_user_id=admin_id, tmdb_id=1, media_type="movie", may_overrule=True,
        )

    forget.assert_called_once()


@pytest.mark.parametrize("detail", [{"error": "tmdb_detail_failed"}, {"id": None, "title": "", "poster": ""}])
@pytest.mark.parametrize("role", ["viewer", "admin"])
async def test_a_title_tmdb_cannot_name_is_not_recorded(client, db_session, make_user, tmdb, detail, role):
    await make_user("carol", role=role)
    sign_in(client, "carol")
    tmdb.return_value = detail

    answer = await client.post(REPORT_URL, json=FILM)

    assert (answer.status_code, answer.json()["detail"]) == (503, "title_unavailable")
    assert await marks(db_session) == []


@pytest.mark.parametrize("body", [
    {**FILM, "title": "Another title"},
    {**FILM, "status": "confirmed"},
    {**FILM, "media_type": "person"},
    {**FILM, "tmdb_id": 0},
    {**FILM, "tmdb_id": 2**31},
])
async def test_the_browser_only_says_which_title(client, db_session, alice, body):
    assert (await client.post(REPORT_URL, content=json.dumps(body))).status_code == 422
    assert await marks(db_session) == []


async def test_a_visitor_cannot_report(client, db_session):
    assert (await client.post(REPORT_URL, json=FILM)).status_code == 401
    assert await marks(db_session) == []


async def test_reports_are_rate_limited_per_member(client, alice):
    answers = [await client.post(REPORT_URL, json=FILM) for _ in range(11)]

    assert [a.status_code for a in answers] == [200] * 10 + [429]
