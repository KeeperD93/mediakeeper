"""A member cannot tell a title nobody reported from one waiting since somebody else's report."""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from constants.adult_marks import MARK_PENDING, MAX_PENDING_PER_MEMBER
from models.portal.profile import UserProfile
from services.portal import adult_marks
from services.portal._gdpr_collect import collect_full_user_data
from services.portal.discover_details import _details
from tests._adult_marks_helpers import (
    FILM,
    REPORT_URL,
    add_mark,
    marks,
    reports,
    sign_in,
    tmdb_client,
)

pytestmark = pytest.mark.asyncio

KNOWN = {"tmdb_id": 1, "media_type": "movie"}  # Alice reported it
FRESH = {"tmdb_id": 2, "media_type": "movie"}  # nobody did
DETAIL = {"id": 1, "title": "Test Movie", "year": "2024", "poster": ""}


@pytest.fixture(autouse=True)
def tmdb():
    with patch("services.portal.title_from_tmdb.get_media_detail", AsyncMock(return_value=DETAIL)) as lookup:
        yield lookup


@pytest.fixture
async def bob(client, db_session, make_user):
    alice = await make_user("alice", role="viewer")
    await add_mark(db_session, 1, status=MARK_PENDING, reporters=(alice.id,))
    user = await make_user("bob", role="viewer")
    sign_in(client, "bob")
    return user


async def _report_both(client) -> list[tuple[int, dict]]:
    answers = [await client.post(REPORT_URL, json=title) for title in (KNOWN, FRESH)]
    return [(answer.status_code, answer.json()) for answer in answers]


async def test_the_answer_is_the_same_and_costs_the_same_call(client, bob, tmdb):
    """The call to TMDB is nearly all of the time a report takes."""
    known, fresh = await _report_both(client)

    assert known == fresh == (200, {"status": "received"})
    assert [call.args[1] for call in tmdb.await_args_list] == [1, 2]


async def test_a_tmdb_failure_answers_the_same(client, db_session, bob, tmdb):
    tmdb.return_value = {"error": "tmdb_detail_failed"}

    known, fresh = await _report_both(client)

    assert known == fresh == (503, {"detail": "title_unavailable"})
    assert len(await marks(db_session)) == 1


async def test_the_page_says_it_waits_in_both_cases(client, bob, monkeypatch):
    page = tmdb_client([])
    page.get.return_value.json.return_value = {**FILM, "genres": [{"id": 18, "name": "Drama"}]}
    monkeypatch.setattr(_details, "get_external_client", lambda: page)
    monkeypatch.setattr(_details, "_get_tmdb_key", AsyncMock(return_value="k"))
    monkeypatch.setattr(_details, "merge_original_language_videos", AsyncMock())

    async def reported() -> list[bool]:
        pages = [await client.get(f"/api/portal/catalog/detail/movie/{n}") for n in (1, 2)]
        return [answer.json()["adult_reported"] for answer in pages]

    assert await reported() == [False, False]
    await _report_both(client)
    assert await reported() == [True, True]


async def test_the_cap_counts_both(client, db_session, bob):
    for n in range(MAX_PENDING_PER_MEMBER - 1):
        await add_mark(db_session, 100 + n, status=MARK_PENDING, reporters=(bob.id,))

    known, fresh = await _report_both(client)
    assert (known[0], fresh[0]) == (200, 409)

    # At the cap, the refusal is the same whoever reported the title before.
    carols = await add_mark(db_session, 3, status=MARK_PENDING)
    refused = await client.post(REPORT_URL, json={**KNOWN, "tmdb_id": carols.tmdb_id})
    assert (refused.status_code, refused.json()) == fresh


async def test_the_export_holds_both(client, db_session, bob):
    await _report_both(client)
    profile = (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == bob.id)
    )).scalar_one()

    exported = await collect_full_user_data(db_session, bob, profile)

    assert [row["tmdb_id"] for row in exported["adult_mark_reports"]] == [1, 2]
    assert [report[2] for report in await reports(db_session)][1:] == [bob.id, bob.id]
