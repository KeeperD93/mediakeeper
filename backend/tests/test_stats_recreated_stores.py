"""What hangs off a recreated title moves with it, or nothing moves at all.

The playback rows are covered next door; these tests pin the stores that only
name a title — the XP already paid above all, since a grant left on a dead id is
paid a second time the same day — and the guard that sends the whole relink back
when a store comes out of shape.
"""
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from models.healthcheck import HealthCheckResult
from models.ignored_duplicate import IgnoredDoublon
from models.playback_stats import PlaybackSession
from models.portal.xp_ledger import XpLedger
from models.subtitle_history import SubtitleDownload
from models.watchlist_scans import WatchlistScan
from services.portal.xp._watch import WatchedTitle, _paid_lately
from services.stats_aggregator.recreated._stores import _recount, _row_census
from services.watchlist_scanner import _state as watchlist_state
from tests._stats_recreated_helpers import _client, _episode, _run
from tests._watch_xp_helpers import account

pytestmark = pytest.mark.asyncio

WATCHED_AT = datetime(2026, 3, 7, 20, 0, tzinfo=UTC)
RECOUNT = "services.stats_aggregator.recreated._stores._recount"


async def _relink(db, **kwargs):
    """Relink one recreated episode: ``old-1`` becomes ``new-1``."""
    db.add(_episode("k1", "old-1", 1, 1))
    await db.commit()
    client = _client(
        alive=("new-1", "series-new"),
        series=({"Id": "series-new", "Name": "Test Series"},),
        episodes=({"Id": "new-1", "ParentIndexNumber": 1, "IndexNumber": 1},),
        names={"series-new": "Test Series"},
    )
    return await _run(db, client, apply=True, **kwargs)


def _title(item_id: str, completion_id: int = 5) -> WatchedTitle:
    """A watched title as the XP guard reads one."""
    return WatchedTitle(
        id=completion_id, item_id=item_id, item_type="Episode",
        runtime_seconds=1400, exclusive_seconds=1400, completed_at=WATCHED_AT,
    )


async def test_the_xp_already_paid_follows_the_new_id(db_session):
    """Left behind, the guard pays the same episode a second time within the day."""
    alice = await account(db_session, "alice")
    db_session.add(XpLedger(
        user_id=alice, action="watch_episode", reference="old-1:c5", xp=8,
        created_at=WATCHED_AT,
    ))
    await db_session.commit()

    out = await _relink(db_session)

    assert out["rewritten"]["xp_ledger"] == 1
    assert (await db_session.execute(select(XpLedger.reference))).scalar_one() == "new-1:c5"
    # The guard recognises the grant again, so the second viewing earns nothing.
    assert await _paid_lately(db_session, alice, "watch_episode", _title("new-1")) is True


async def test_a_reference_that_is_not_an_item_id_stays_put(db_session):
    """A request's reference is its own number; ``6`` is also somebody's old id."""
    alice = await account(db_session, "alice")
    db_session.add(XpLedger(user_id=alice, action="request_created", reference="old-1", xp=5))
    await db_session.commit()

    out = await _relink(db_session)

    assert out["rewritten"]["xp_ledger"] == 0
    assert (await db_session.execute(select(XpLedger.reference))).scalar_one() == "old-1"


async def test_an_xp_row_whose_new_reference_is_taken_is_left_alone(db_session):
    """Both rows are the same grant: moving one would claim it twice."""
    alice = await account(db_session, "alice")
    db_session.add(XpLedger(user_id=alice, action="watch_episode", reference="old-1", xp=8))
    db_session.add(XpLedger(user_id=alice, action="watch_episode", reference="new-1", xp=8))
    await db_session.commit()

    out = await _relink(db_session)

    assert out["rewritten"]["xp_ledger"] == 0
    kept = (await db_session.execute(select(XpLedger.reference))).scalars().all()
    assert sorted(kept) == ["new-1", "old-1"]


async def test_the_health_scan_and_the_series_it_hangs_under_follow(db_session):
    db_session.add(HealthCheckResult(
        item_id="old-1", item_name="Episode 1", item_type="Episode",
        series_id="series-old", series_name="Test Series", severity="warning",
    ))
    await db_session.commit()

    out = await _relink(db_session)

    assert out["rewritten"]["healthcheck_results"] == 1
    assert out["rewritten"]["healthcheck_series"] == 1
    row = (await db_session.execute(select(HealthCheckResult))).scalar_one()
    assert (row.item_id, row.series_id) == ("new-1", "series-new")


async def test_the_scans_of_its_other_episodes_follow_the_id_its_own_had(db_session):
    """Nobody watched the second one, and the play of the first says nothing of its series: its scan does."""
    db_session.add_all([HealthCheckResult(
        item_id=item, item_name=item, item_type="Episode", series_id=series_id, series_name=name, severity="info",
    ) for item, series_id, name in (("old-1", "series-old", "Test Series"), ("old-2", "series-old", "Test Series"), ("x", "series-old", "Another Series"))])
    out = await _relink(db_session)

    assert out["rewritten"]["healthcheck_series"] == 2
    scans = await db_session.execute(select(HealthCheckResult.item_id, HealthCheckResult.series_id))
    assert dict(scans.all()) == {"new-1": "series-new", "old-2": "series-new", "x": "series-old"}


async def test_a_duplicate_set_aside_keeps_its_place(db_session):
    db_session.add(IgnoredDoublon(doublon_key="old-1_2", title="Episode 1"))
    db_session.add(IgnoredDoublon(doublon_key="test movie", title="Test Movie"))
    await db_session.commit()

    out = await _relink(db_session)

    assert out["rewritten"]["ignored_doublons"] == 1
    kept = (await db_session.execute(select(IgnoredDoublon.doublon_key))).scalars().all()
    assert sorted(kept) == ["new-1_2", "test movie"]


async def test_the_subtitle_history_stays_attached(db_session):
    db_session.add(SubtitleDownload(
        emby_item_id="old-1", media_name="Episode 1", media_type="Episode",
        os_file_id=12345, language="fr", destination="/media/sub.srt",
    ))
    await db_session.commit()

    out = await _relink(db_session)

    assert out["rewritten"]["subtitle_downloads"] == 1
    assert (await db_session.execute(
        select(SubtitleDownload.emby_item_id)
    )).scalar_one() == "new-1"


async def test_the_calendar_goes_and_what_nothing_rebuilds_at_once_stays(db_session):
    """Both hold stale series ids: the next read rebuilds a month, only the next daily scan the other."""
    scan = {"series": [{"tmdb_id": 1, "series_id": "series-old"}], "total_missing": 5}
    for key in ("calendar.2026-01", "tracked", "ignored"):
        db_session.add(WatchlistScan(scan_key=key, data="[]"))
    db_session.add(WatchlistScan(scan_key="scan_results", data=json.dumps(scan)))
    await db_session.commit()
    watchlist_state.set_cache(None)
    watchlist_state._calendar_cache["2026-01"] = [{"name": "Test Series"}]

    try:
        await _relink(db_session)

        kept = (await db_session.execute(select(WatchlistScan.scan_key))).scalars().all()
        assert sorted(kept) == ["ignored", "scan_results", "tracked"]
        assert not watchlist_state._calendar_cache
        assert await watchlist_state.get_scan_results(db_session) == scan
    finally:
        watchlist_state.set_cache(None)
        watchlist_state.invalidate_calendar_cache()


async def _one_row_short(db, census):
    """Count back as if a ledger row had vanished during the rewrite."""
    counts = {label: counted for label, (_, counted) in census.items()}
    counts["xp_ledger"] -= 1
    return counts


async def test_a_store_losing_a_row_sends_the_whole_relink_back(db_session):
    """Nothing is written, the history included: a half-moved ledger is worse."""
    alice = await account(db_session, "alice")
    db_session.add(XpLedger(user_id=alice, action="watch_episode", reference="old-1:c5", xp=8))
    await db_session.commit()

    with patch(RECOUNT, AsyncMock(side_effect=_one_row_short)):
        out = await _relink(db_session)

    assert out["error"] == "row_total_changed"
    assert out["applied"] is False
    assert (await db_session.execute(select(PlaybackSession.item_id))).scalar_one() == "old-1"
    assert (await db_session.execute(select(XpLedger.reference))).scalar_one() == "old-1:c5"


async def test_xp_earned_while_the_relink_runs_does_not_trip_the_guard(db_session):
    """The count stops at the ids the rewrite found, so a viewer earning XP
    meanwhile is not mistaken for a row the rewrite conjured up."""
    alice = await account(db_session, "alice")
    db_session.add(XpLedger(user_id=alice, action="watch_episode", reference="old-1:c5", xp=8))
    await db_session.commit()

    census = await _row_census(db_session)
    db_session.add(XpLedger(user_id=alice, action="watch_movie", reference="other-1:c9", xp=40))
    await db_session.commit()

    assert (await _recount(db_session, census))["xp_ledger"] == census["xp_ledger"][1]


async def test_an_old_grant_without_a_completion_follows_too(db_session):
    """The former rule wrote ``<item_id>`` alone, or with a date behind it."""
    alice = await account(db_session, "alice")
    db_session.add(XpLedger(
        user_id=alice, action="watch_movie", reference="old-1", xp=8,
        created_at=WATCHED_AT - timedelta(hours=1),
    ))
    await db_session.commit()

    out = await _relink(db_session)

    assert out["rewritten"]["xp_ledger"] == 1
    assert (await db_session.execute(select(XpLedger.reference))).scalar_one() == "new-1"
