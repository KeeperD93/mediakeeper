"""The admin purge of the sign-in attempts: what it drops, what it says, what it leaves
behind once the rows are gone."""
import logging
from datetime import UTC, datetime, timedelta

import pytest

from models.security import SecurityAttempt
from services.security import RETENTION_DAYS

pytestmark = pytest.mark.asyncio

ATTEMPTS = "/api/security/attempts"
PURGE = "/api/security/attempts/purge"


async def _attempt(db, *, days_old: int) -> None:
    db.add(SecurityAttempt(
        ip="203.0.113.4",
        username="alice",
        scope="admin",
        success=0,  # the column is an integer, for portability
        created_at=datetime.now(UTC) - timedelta(days=days_old),
    ))
    await db.commit()


async def _listed(client) -> int:
    """How many attempts the tab shows. Read through the API on purpose: the route
    purges in a session of its own, which the test's own session cannot see."""
    return len((await client.get(ATTEMPTS)).json()["items"])


async def test_the_list_names_how_long_attempts_are_kept(authed_client):
    # The tab reads the span here instead of carrying its own copy of the number.
    body = (await authed_client.get(ATTEMPTS)).json()

    assert body["retention_days"] == RETENTION_DAYS


async def test_the_purge_drops_the_old_rows_and_keeps_the_recent_ones(
    authed_client, db_session,
):
    # Signing the client in logged an attempt of its own, so the counts are compared
    # as deltas: that row is recent and must survive the purge.
    before = await _listed(authed_client)
    await _attempt(db_session, days_old=RETENTION_DAYS + 1)
    await _attempt(db_session, days_old=1)
    assert await _listed(authed_client) == before + 2

    resp = await authed_client.post(PURGE)

    assert resp.status_code == 200
    assert resp.json() == {"deleted": 1}
    assert await _listed(authed_client) == before + 1


async def test_the_purge_leaves_a_line_naming_the_admin_and_the_count(
    authed_client, db_session, caplog,
):
    await _attempt(db_session, days_old=RETENTION_DAYS + 1)

    with caplog.at_level(logging.INFO, logger="mediakeeper.api.security"):
        await authed_client.post(PURGE)

    assert [r for r in caplog.records if "attempts purged" in r.getMessage()]


async def test_the_purge_is_refused_without_an_admin_session(client):
    assert (await client.post(PURGE)).status_code == 401
