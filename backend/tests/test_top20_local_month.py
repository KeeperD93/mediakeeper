"""The Top 20 of the month starts over at midnight on the clock of the instance."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from api.portal import top20
from models.playback_stats import PlaybackSession
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.settings import set_setting
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

pytestmark = pytest.mark.asyncio

SECOND, MINUTE = timedelta(seconds=1), timedelta(minutes=1)
PARIS_MIDNIGHT = datetime(2026, 12, 31, 23, tzinfo=UTC)


@pytest.fixture
async def titles(client, db_session, monkeypatch):
    """The titles of the Top 20 at a moment, as a member reads them."""
    await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    monkeypatch.setattr(top20, "get_active_media_source", AsyncMock(return_value=None))

    async def at(moment: datetime) -> set[str]:
        class _Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment

        monkeypatch.setattr(top20, "datetime", _Frozen)
        answer = await client.get("/api/portal/top20")
        assert answer.status_code == 200
        return {item["title"] for item in answer.json()["items"]}
    return at


async def _watched(db, title: str, started: datetime, item_type: str = "Movie") -> None:
    db.add(PlaybackSession(
        session_key=title, user_id="emby-alice", user_name="alice", item_id=f"item-{title}",
        item_name=title, series_name=title if item_type == "Episode" else None, item_type=item_type,
        started_at=started, last_seen_at=started, ended_at=started + 100 * MINUTE,
        duration_ticks=60_000_000_000, position_ticks=60_000_000_000,
    ))
    await db.commit()


@pytest.mark.parametrize(("zone", "midnight"), [
    ("Pacific/Kiritimati", datetime(2026, 12, 31, 10, tzinfo=UTC)),
    ("Pacific/Pago_Pago", datetime(2027, 1, 1, 11, tzinfo=UTC)),
    ("Europe/Paris", PARIS_MIDNIGHT),
    ("UTC", datetime(2027, 1, 1, tzinfo=UTC)),
])
async def test_the_month_starts_at_midnight_in_the_zone(db_session, titles, zone, midnight):
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, zone)
    await _watched(db_session, "Test Movie of December", midnight - SECOND)
    await _watched(db_session, "Test Movie of January", midnight)
    await _watched(db_session, "Test Show of December", midnight - SECOND, "Episode")
    await _watched(db_session, "Test Show of January", midnight, "Episode")

    assert await titles(midnight + timedelta(days=2)) == {"Test Movie of January", "Test Show of January"}


async def test_the_month_before_is_not_served_from_the_cache(db_session, titles):
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    await _watched(db_session, "Test Movie", PARIS_MIDNIGHT - 5 * MINUTE)

    assert await titles(PARIS_MIDNIGHT - SECOND) == {"Test Movie"}
    assert await titles(PARIS_MIDNIGHT) == set()
