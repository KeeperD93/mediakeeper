"""What a relink moved is kept: once two ids are one, the history alone no longer tells."""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select, update

from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.audit import AdminAuditLog
from services.stats_aggregator.recreated import _journal, _repair
from tests._stats_recreated_helpers import CLIENT, EMBY, SOURCE, _client, _episode, _run

pytestmark = pytest.mark.asyncio

RECOUNT = "services.stats_aggregator.recreated._stores._recount"


def _server():
    return _client(
        alive=("new-1", "new-2"),
        series=({"Id": "series-new", "Name": "Test-Series"},),
        episodes=[{"Id": f"new-{n}", "ParentIndexNumber": 1, "IndexNumber": n} for n in (1, 2)],
        names={"series-new": "Test-Series"},
    )


async def _played(db):
    """Two plays of a recreated episode, one of the next, one already on the new id, and one of an
    episode the series no longer has."""
    plays = [
        _episode("first", "old-1", 1, 1), _episode("again", "old-1", 1, 1), _episode("next", "old-2", 1, 2),
        _episode("since", "new-1", 1, 1, series_name="Test-Series"), _episode("left", "old-9", 1, 9),
    ]
    # One was recorded before the plays kept their series, one already knows the new one.
    for play, series_id in zip(plays, ("series-old", None, "series-new", "series-new", "series-old"), strict=True):
        play.series_id = series_id
    db.add_all(plays)
    await db.flush()
    db.add_all(PlaybackCompletion(
        session_id=play.id, user_id="u1", user_name="User One", item_id=play.item_id, item_type="Episode",
        item_name=play.item_name, series_name=play.series_name, series_id=play.series_id,
        runtime_seconds=1400, watched_seconds=1400,
        completed_at=datetime(2026, 1, 1, tzinfo=UTC),
    ) for play in plays)
    await db.commit()


async def _state(db):
    return [
        (await db.execute(select(key, model.item_id, model.series_name, model.series_id).order_by(key))).all()
        for model, key in ((PlaybackSession, PlaybackSession.id), (PlaybackCompletion, PlaybackCompletion.session_id))
    ]


async def _entries(db):
    return (await db.execute(select(AdminAuditLog).order_by(AdminAuditLog.id))).scalars().all()


@pytest.mark.parametrize("chunk", [1, 1000])
async def test_the_journal_is_enough_to_put_the_history_back(db_session, monkeypatch, chunk):
    monkeypatch.setattr(_journal, "CHUNK", chunk)
    monkeypatch.setattr(_repair, "CHUNK", chunk)
    await _played(db_session)
    before = await _state(db_session)

    out = await _run(db_session, _server(), apply=True)
    assert (out["applied"], await _state(db_session) != before) == (True, True)

    [entry] = await _entries(db_session)
    assert (entry.action, entry.admin_user_id, entry.target_user_id) == ("system.history_relinked", None, None)
    assert {old: move["to"] for old, move in entry.payload["items"].items()} == {"old-1": "new-1", "old-2": "new-2"}
    moved = [
        *(("item_id", old, move["plays"]) for old, move in entry.payload["items"].items()),
        *(("series_name", old, move["plays"]) for old, move in entry.payload["series"].items()),
        *(("series_id", move["from"], move["plays"]) for move in entry.payload["series_ids"]),
    ]
    for column, old, plays in moved:
        for model, key in ((PlaybackSession, PlaybackSession.id), (PlaybackCompletion, PlaybackCompletion.session_id)):
            await db_session.execute(update(model).where(key.in_(plays)).values({column: old}))
    assert await _state(db_session) == before


async def test_a_relink_sent_back_leaves_no_trace(db_session):
    async def one_row_short(_db, census):
        return {label: counted - 1 for label, (_, counted) in census.items()}

    await _played(db_session)
    with patch(RECOUNT, AsyncMock(side_effect=one_row_short)):
        out = await _run(db_session, _server(), apply=True)

    assert (out["error"], await _entries(db_session)) == ("row_total_changed", [])


async def test_nothing_is_noted_when_nothing_moves(db_session):
    await _played(db_session)

    await _run(db_session, _server())
    assert await _entries(db_session) == []

    await _run(db_session, _server(), apply=True)
    await _run(db_session, _server(), apply=True)
    assert len(await _entries(db_session)) == 1


async def test_the_journal_names_the_admin_who_asked(authed_client, db_session):
    await _played(db_session)
    with patch(SOURCE, AsyncMock(return_value=EMBY)), patch(CLIENT, return_value=_server()):
        res = await authed_client.post("/api/stats/migrate/recreated-items", json={"apply": True})

    assert res.json()["applied"] is True
    [entry] = await _entries(db_session)
    assert entry.admin_user_id is not None
