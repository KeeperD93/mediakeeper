"""Plays that go leave their date in the journal of whoever they were of."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from models.playback_stats import PlaybackSession
from models.portal.audit import AdminAuditLog
from services.portal.admin_users_constants import ACTION_USER_PLAYS_ERASED
from services.stats import (
    delete_user_stats,
    merge_user_stats,
    purge_jellystats_import,
)
from tests._portal_profile_helpers import make_portal_user

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)


async def _play(db, name: str, n: int, *, key: str = "play", item_type: str = "Movie", emby_id: str | None = None) -> int:
    row = PlaybackSession(
        session_key=f"{key}_{name}-{n}", user_id=emby_id or f"emby-{name}", user_name=name, item_id=f"film-{n}", item_name="Test Movie",
        item_type=item_type, started_at=NOW - timedelta(days=n), is_active=False,
    )
    db.add(row)
    await db.flush()
    return row.id


async def _noted(db) -> dict[int, tuple[int | None, dict]]:
    rows = (await db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == ACTION_USER_PLAYS_ERASED))).all()
    assert len({row.target_user_id for row in rows}) == len(rows)
    return {row.target_user_id: (row.admin_user_id, row.payload) for row in rows}


@pytest.fixture
async def members(db_session) -> dict[str, int]:
    return {name: (await make_portal_user(db_session, username=name))[0].id for name in ("alice", "bob", "carol")}


async def test_an_import_taken_back_is_noted_for_each_player_it_told_of(db_session, members):
    for n, (name, key) in enumerate((("alice", "js"), ("alice", "jsplugin"), ("alice", "play"), ("bob", "js"), ("carol", "play"), ("frank", "js"))):
        await _play(db_session, name, n, key=key)
    await db_session.commit()

    await purge_jellystats_import(db_session, admin_user_id=99)

    assert await _noted(db_session) == {members["alice"]: (99, {"plays": 2}), members["bob"]: (99, {"plays": 1})}
    await purge_jellystats_import(db_session)  # nothing left: nothing to say
    assert len(await _noted(db_session)) == 2


async def test_plays_erased_from_the_activity_are_noted_music_aside(authed_client, db_session, admin_user, members):
    first, second = [await _play(db_session, "alice", n) for n in range(2)]
    song = await _play(db_session, "bob", 1, item_type="Audio")
    await db_session.commit()

    assert (await authed_client.delete(f"/api/stats/activity/{first}")).status_code == 200
    assert await _noted(db_session) == {members["alice"]: (admin_user.id, {"plays": 1})}
    assert (await authed_client.post("/api/stats/activity/bulk-delete", json={"ids": [second, song, 999]})).status_code == 200

    rows = (await db_session.scalars(select(AdminAuditLog).where(AdminAuditLog.action == ACTION_USER_PLAYS_ERASED))).all()
    assert [(row.target_user_id, row.payload) for row in rows] == [(members["alice"], {"plays": 1})] * 2


async def test_statistics_erased_or_given_to_another_are_noted_for_whoever_loses_them(db_session, members):
    await _play(db_session, "alice", 1)
    await _play(db_session, "bob", 1)
    await _play(db_session, "carol", 1)
    # Before the media server was installed again: hers all the same, by its name.
    await _play(db_session, "carol", 2, emby_id="emby-former")
    await db_session.commit()

    await delete_user_stats(db_session, "emby-alice", admin_user_id=99)
    await merge_user_stats(db_session, "emby-former", "emby-carol", admin_user_id=99)
    assert await _noted(db_session) == {members["alice"]: (99, {"plays": 1})}

    await merge_user_stats(db_session, "emby-carol", "emby-bob", admin_user_id=99)
    assert (await _noted(db_session))[members["carol"]] == (99, {"plays": 2})
    assert members["bob"] not in await _noted(db_session)


async def test_nothing_is_noted_when_nothing_was_erased(db_session, members, monkeypatch):
    """The trace and the plays go together, or not at all."""
    await _play(db_session, "alice", 1, key="js")
    await db_session.commit()

    left = []

    async def broken() -> None:
        left.append(await db_session.scalar(select(func.count()).select_from(PlaybackSession)))
        raise ConnectionError

    monkeypatch.setattr(db_session, "commit", broken)
    with pytest.raises(ConnectionError):
        await purge_jellystats_import(db_session)
    monkeypatch.undo()
    await db_session.rollback()
    assert left == [0]  # both were ready by the only commit there is
    assert await _noted(db_session) == {}
    assert (await db_session.scalars(select(PlaybackSession.id))).all()
