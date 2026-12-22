"""The titles a member reported as adult: theirs to download, and anonymous once they are gone."""
import json
import zipfile
from io import BytesIO

import pytest

from constants.adult_marks import MARK_CONFIRMED, MARK_PENDING, MARK_REJECTED
from services.portal.adult_marks_cache import confirmed_marks
from services.portal.gdpr import purge_pending_deletions
from tests._adult_marks_helpers import add_mark, marks, reports, sign_in
from tests._gdpr_erased_helpers import gdpr_on, member

pytestmark = pytest.mark.asyncio


async def test_the_export_holds_their_reports_and_not_the_decision(client, db_session):
    await gdpr_on(db_session)
    alice = await member(db_session, overdue=False)
    bob = await member(db_session, "bob", guid="EMBY-BOB", overdue=False)
    await add_mark(db_session, 1, status=MARK_REJECTED, reporters=(bob.id, alice.id), reviewer_user_id=bob.id, year=2024)
    await add_mark(db_session, 2, status=MARK_PENDING, reporters=(bob.id,))
    sign_in(client, "alice")

    answer = await client.get("/api/portal/me/export")

    with zipfile.ZipFile(BytesIO(answer.content)) as archive:
        (row,) = json.loads(archive.read("adult_mark_reports.json"))
        readme = archive.read("README.txt").decode()
    assert row.pop("id") and row.pop("created_at")
    assert row == {"tmdb_id": 1, "media_type": "movie", "title": "Test Movie", "year": 2024}
    assert "what an administrator decided about the titles you reported" in readme


async def test_a_purge_keeps_the_decisions_and_forgets_who_reported(db_session):
    await gdpr_on(db_session)
    alice = await member(db_session)
    await add_mark(db_session, 1, status=MARK_CONFIRMED, reporters=(alice.id,), reviewer_user_id=alice.id)
    bob = await member(db_session, "bob", guid="EMBY-BOB", overdue=False)
    await add_mark(db_session, 2, status=MARK_PENDING, reporters=(alice.id, bob.id))

    assert await purge_pending_deletions(db_session) == 1

    assert [(m.tmdb_id, m.status, m.reviewer_user_id) for m in await marks(db_session)] == [
        (1, MARK_CONFIRMED, None), (2, MARK_PENDING, None),
    ]
    assert await reports(db_session) == [(2, "movie", bob.id)]
    assert await confirmed_marks(db_session) == {(1, "movie")}
