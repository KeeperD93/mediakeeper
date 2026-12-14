"""The admin routes of the pause days: rights, limits, merging, trace and digest cache."""
import json
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from constants.streak_pauses import MAX_PAUSE_DAYS_AHEAD
from models.portal.audit import AdminAuditLog
from models.settings import Setting
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal import daily_digest, streak_pauses
from services.portal.streak_pauses import STREAK_PAUSES_KEY, load_paused_days
from services.settings import set_setting
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

URL = "/api/portal/admin/streak-pauses"


async def _sign_in(client, db, role: str = "admin") -> int:
    user, _ = await make_portal_user(db, username="alice", role=role)
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    return user.id


async def _store(db, *spans: tuple[str, str]) -> None:
    await set_setting(db, STREAK_PAUSES_KEY, json.dumps([
        {"start": start, "end": end, "origin": "auto", "created_at": "2026-01-01T00:00:00+00:00"}
        for start, end in spans
    ]))


def _spans(response) -> list[tuple[str, str, str]]:
    assert response.status_code == 200, response.text
    return [(pause["start"], pause["end"], pause["origin"]) for pause in response.json()["pauses"]]


def _today(monkeypatch, moment: datetime) -> None:
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment

    monkeypatch.setattr(streak_pauses, "datetime", _Frozen)


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["viewer", "moderator"])
async def test_the_routes_are_for_admins(client, db_session, role):
    await _sign_in(client, db_session, role)
    await _store(db_session, ("2026-03-01", "2026-03-02"))
    assert (await client.get(URL)).status_code == 403
    assert (await client.post(URL, json={"start": "2026-03-05", "end": "2026-03-05"})).status_code == 403
    assert (await client.delete(f"{URL}/2026-03-01")).status_code == 403
    assert len(await load_paused_days(db_session)) == 2


@pytest.mark.asyncio
async def test_the_routes_need_a_session(client, db_session):
    assert (await client.get(URL)).status_code == 401
    assert (await client.post(URL, json={"start": "2026-03-05", "end": "2026-03-05"})).status_code == 401
    assert (await client.delete(f"{URL}/2026-03-05")).status_code == 401


@pytest.mark.asyncio
async def test_a_pause_is_declared_listed_and_removed(client, db_session):
    await _sign_in(client, db_session)
    assert _spans(await client.get(URL)) == []

    await client.post(URL, json={"start": "2026-03-01", "end": "2026-03-03"})
    added = await client.post(URL, json={"start": "2026-04-01", "end": "2026-04-01"})
    both = [("2026-04-01", "2026-04-01", "manual"), ("2026-03-01", "2026-03-03", "manual")]
    assert _spans(added) == both
    assert _spans(await client.get(URL)) == both

    assert _spans(await client.delete(f"{URL}/2026-03-01")) == both[:1]
    assert await load_paused_days(db_session) == {date(2026, 4, 1)}


@pytest.mark.asyncio
async def test_a_pause_merges_with_those_it_overlaps_and_no_other(client, db_session):
    await _sign_in(client, db_session)
    await _store(
        db_session,
        ("2026-03-01", "2026-03-04"), ("2026-03-08", "2026-03-08"), ("2026-03-11", "2026-03-12"),
    )
    # Next to the last one, without a day in common: that one stays apart.
    merged = await client.post(URL, json={"start": "2026-03-04", "end": "2026-03-10"})
    assert _spans(merged) == [("2026-03-11", "2026-03-12", "auto"), ("2026-03-01", "2026-03-10", "manual")]
    # The other way round: its last day is the first of the one it stretches over.
    merged = await client.post(URL, json={"start": "2026-02-20", "end": "2026-03-01"})
    assert _spans(merged) == [("2026-03-11", "2026-03-12", "auto"), ("2026-02-20", "2026-03-10", "manual")]


@pytest.mark.asyncio
async def test_the_longest_and_earliest_pause_can_be_read_back(client, db_session):
    await _sign_in(client, db_session)
    year = ("2000-01-01", "2000-12-31", "manual")  # a leap year: 366 days
    assert _spans(await client.post(URL, json={"start": year[0], "end": year[1]})) == [year]
    assert len(await load_paused_days(db_session)) == 366


@pytest.mark.asyncio
async def test_a_refused_pause_changes_nothing(client, db_session, monkeypatch):
    await _sign_in(client, db_session)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Pacific/Auckland")
    await _store(db_session, ("2025-01-01", "2025-01-02"))
    # The 11th in UTC, already the 12th in Auckland.
    _today(monkeypatch, datetime(2026, 3, 11, 18, tzinfo=UTC))
    latest = date(2026, 3, 12) + timedelta(days=MAX_PAUSE_DAYS_AHEAD)
    refused = {
        "pause_end_before_start": ("2026-03-02", "2026-03-01"),
        "pause_out_of_range": ("1999-12-31", "2000-01-01"),
        # 366 days alone, one more with the period it overlaps.
        "pause_too_long": ("2025-01-02", "2026-01-02"),
    }
    for code, (start, end) in refused.items():
        response = await client.post(URL, json={"start": start, "end": end})
        assert (response.status_code, response.json()["detail"]) == (422, code)
    too_far = {"start": "2026-03-01", "end": (latest + timedelta(days=1)).isoformat()}
    assert (await client.post(URL, json=too_far)).json()["detail"] == "pause_out_of_range"
    missing = await client.delete(f"{URL}/2025-01-02")
    assert (missing.status_code, missing.json()["detail"]) == (404, "pause_not_found")

    assert _spans(await client.get(URL)) == [("2025-01-01", "2025-01-02", "auto")]
    assert (await db_session.execute(select(AdminAuditLog))).scalars().all() == []
    assert len(_spans(await client.post(URL, json={"start": "2026-03-01", "end": latest.isoformat()}))) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    {}, {"start": "2026-03-01"}, {"start": "2026-03-01", "end": "soon"},
    {"start": "2026-03-01", "end": "2026-03-01", "origin": "auto"},
])
async def test_a_malformed_body_is_refused(client, db_session, body):
    await _sign_in(client, db_session)
    assert (await client.post(URL, json=body)).status_code == 422
    assert await load_paused_days(db_session) == frozenset()


@pytest.mark.asyncio
async def test_each_change_is_traced_and_drops_the_digest_cache(client, db_session, monkeypatch):
    admin = await _sign_in(client, db_session)
    await _store(db_session, ("2026-03-01", "2026-03-02"))
    events, commit = [], AsyncSession.commit

    async def spied_commit(session):
        await commit(session)
        events.append("commit")

    monkeypatch.setattr(AsyncSession, "commit", spied_commit)
    monkeypatch.setattr(daily_digest, "clear_cache", lambda: events.append("clear"))

    await client.get(URL)
    assert events == []
    await client.post(URL, json={"start": "2026-03-02", "end": "2026-03-03"})
    # The other way round, a digest built in between would cache the old streak.
    assert events == ["commit", "clear"]
    await client.delete(f"{URL}/2026-03-01")
    assert events == ["commit", "clear"] * 2

    added, removed = (await db_session.execute(select(AdminAuditLog).order_by(AdminAuditLog.id))).scalars()
    assert (added.action, added.admin_user_id) == ("system.streak_pause_added", admin)
    assert (added.payload["added"]["start"], added.payload["added"]["end"]) == ("2026-03-01", "2026-03-03")
    assert [pause["end"] for pause in added.payload["merged"]] == ["2026-03-02"]
    assert (removed.action, removed.admin_user_id) == ("system.streak_pause_removed", admin)
    assert removed.payload["removed"]["start"] == "2026-03-01"


@pytest.mark.asyncio
async def test_a_write_locks_the_row_and_reads_it_again(db_session, monkeypatch):
    """Another write landed after this session read the row: it must not be overwritten."""
    await _store(db_session, ("2026-03-01", "2026-03-01"))
    row = (await db_session.execute(select(Setting).where(Setting.key == STREAK_PAUSES_KEY))).scalar_one()
    table = Setting.__table__
    other = json.dumps([{"start": "2026-05-01", "end": "2026-05-01", "origin": "auto", "created_at": ""}])
    await db_session.execute(table.update().where(table.c.key == STREAK_PAUSES_KEY).values(value=other))
    assert row.value != other

    real, statements = db_session.execute, []

    async def spy(statement, *args, **kwargs):
        statements.append(statement)
        return await real(statement, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(db_session, "execute", spy)
        patched.setattr(db_session.get_bind().dialect, "name", "postgresql")
        await streak_pauses.add_detected_pauses(db_session, [date(2026, 6, 1)])

    assert "FOR UPDATE" in str(statements[-1].compile(dialect=postgresql.dialect()))
    await db_session.commit()
    assert await load_paused_days(db_session) == {date(2026, 5, 1), date(2026, 6, 1)}


@pytest.mark.asyncio
async def test_two_first_writes_at_once_keep_both(db_session, monkeypatch):
    """The other write creates the row between our look at it and our own creation."""
    table = Setting.__table__
    other = json.dumps([{"start": "2026-05-01", "end": "2026-05-01", "origin": "auto", "created_at": ""}])
    await db_session.execute(table.delete().where(table.c.key == STREAK_PAUSES_KEY))
    real, looks = db_session.execute, []

    async def other_write_after_the_first_look(statement, *args, **kwargs):
        result = await real(statement, *args, **kwargs)
        if not looks:
            looks.append(1)
            await real(table.insert().values(key=STREAK_PAUSES_KEY, value=other))
        return result

    with monkeypatch.context() as patched:
        patched.setattr(db_session, "execute", other_write_after_the_first_look)
        await streak_pauses.add_detected_pauses(db_session, [date(2026, 6, 1)])
    await db_session.commit()
    assert await load_paused_days(db_session) == {date(2026, 5, 1), date(2026, 6, 1)}
