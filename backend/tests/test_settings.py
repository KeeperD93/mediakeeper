"""Tests for les helpers settings (new tables)."""

import json
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from api.settings_dashboard import DashboardLayoutRequest
from core.encryption import ENCRYPTED_PREFIX, encrypt_value
from models.notification_channels import NotificationChannel
from models.settings import Setting
from services.settings import (
    get_setting, set_setting,
    get_settings_map, set_settings_map,
    get_user_preferences, upsert_user_preferences,
    get_watchlist_data, set_watchlist_data,
    get_notification_channel, set_notification_channel,
)
from services.tmdb import _get_tmdb_key


@pytest.mark.asyncio
async def test_get_set_setting(db_session):
    """get_setting/set_setting sur la table settings classique."""
    val = await get_setting(db_session, "test.key")
    assert val == ""

    await set_setting(db_session, "test.key", "hello")
    val = await get_setting(db_session, "test.key")
    assert val == "hello"

    # Update
    await set_setting(db_session, "test.key", "world")
    val = await get_setting(db_session, "test.key")
    assert val == "world"


@pytest.mark.asyncio
@pytest.mark.parametrize("saved_now", [True, False], ids=["saved now", "saved before"])
async def test_a_key_pasted_with_a_blank_works(db_session, saved_now):
    """The service would refuse it, and the check of the settings accepts it."""
    pasted = {"tmdb.api_key": "test-\r\nkey ", "emby.api_key": "\ttest-key", "opensubtitles.password": " two words "}
    if saved_now:
        await set_settings_map(db_session, pasted)
    else:
        db_session.add_all(Setting(key=key, value=encrypt_value(value)) for key, value in pasted.items())
        await db_session.commit()

    assert await get_settings_map(db_session, list(pasted)) == {
        "tmdb.api_key": "test-key", "emby.api_key": "test-key", "opensubtitles.password": " two words ",
    }
    assert await _get_tmdb_key(db_session) == "test-key"


@pytest.mark.asyncio
async def test_a_key_of_the_environment_is_read_without_its_blanks(db_session, monkeypatch):
    monkeypatch.setenv("TMDB_API_KEY", "test-key \n")
    assert await _get_tmdb_key(db_session) == "test-key"


@pytest.mark.asyncio
async def test_get_set_settings_map(db_session):
    """Bulk accesses must read/write several settings at once."""
    await set_settings_map(db_session, {
        "bulk.one": "1",
        "bulk.two": "2",
    })

    values = await get_settings_map(db_session, ["bulk.one", "bulk.two", "bulk.missing"])

    assert values == {
        "bulk.one": "1",
        "bulk.two": "2",
        "bulk.missing": "",
    }


@pytest.mark.asyncio
async def test_user_preferences(db_session, admin_user):
    """upsert/get user_preferences."""
    row = await get_user_preferences(db_session, admin_user.id)
    assert row is None

    await upsert_user_preferences(db_session, admin_user.id, preferences='{"theme":"dark"}')
    row = await get_user_preferences(db_session, admin_user.id)
    assert row is not None
    assert json.loads(row.preferences)["theme"] == "dark"

    # Update layout without touching preferences
    await upsert_user_preferences(db_session, admin_user.id, dashboard_layout='{"hidden":[]}')
    row = await get_user_preferences(db_session, admin_user.id)
    assert json.loads(row.preferences)["theme"] == "dark"
    assert json.loads(row.dashboard_layout)["hidden"] == []


@pytest.mark.asyncio
async def test_upsert_user_preferences_absorbs_first_write_race(db_session, admin_user, monkeypatch):
    """A concurrent first-save that wins the user_id unique race is adopted as
    the row to update, not surfaced as an IntegrityError (the create path uses
    a SAVEPOINT + reload)."""
    from models.user_preferences import UserPreference
    from services.settings import _kv

    # A row already exists (as if a parallel request just inserted it) but the
    # first lookup misses it, reproducing the SELECT-then-INSERT window.
    db_session.add(UserPreference(user_id=admin_user.id, preferences='{"x":1}'))
    await db_session.commit()

    real_get = _kv.get_user_preferences
    seen = {"n": 0}

    async def _missing_first(db, user_id, **kw):
        seen["n"] += 1
        return None if seen["n"] == 1 else await real_get(db, user_id, **kw)

    monkeypatch.setattr(_kv, "get_user_preferences", _missing_first)

    row = await upsert_user_preferences(db_session, admin_user.id, table_columns='{"t":[10]}')
    assert row.user_id == admin_user.id
    assert json.loads(row.table_columns)["t"] == [10]


@pytest.mark.asyncio
async def test_set_watchlist_data_absorbs_first_write_race(db_session, monkeypatch):
    """A concurrent first-write that wins the scan_key unique race is adopted,
    not surfaced as an IntegrityError (same SAVEPOINT pattern as preferences)."""
    from models.watchlist_scans import WatchlistScan
    from services.settings import _kv

    # A row already exists (a parallel writer just inserted it) but the first
    # lookup misses it, reproducing the SELECT-then-INSERT window.
    db_session.add(WatchlistScan(scan_key="tracked", data='{"old": 1}'))
    await db_session.commit()

    real_get = _kv._get_watchlist_row
    seen = {"n": 0}

    async def _missing_first(db, scan_key):
        seen["n"] += 1
        return None if seen["n"] == 1 else await real_get(db, scan_key)

    monkeypatch.setattr(_kv, "_get_watchlist_row", _missing_first)

    await set_watchlist_data(db_session, "tracked", '{"new": 2}')

    rows = (await db_session.execute(
        select(WatchlistScan).where(WatchlistScan.scan_key == "tracked")
    )).scalars().all()
    assert len(rows) == 1  # no duplicate row created
    assert json.loads(rows[0].data)["new"] == 2  # winning row adopted + data applied


@pytest.mark.asyncio
async def test_watchlist_data(db_session):
    """get/set watchlist_scans."""
    val = await get_watchlist_data(db_session, "scan_results")
    assert val == ""

    await set_watchlist_data(db_session, "scan_results", '{"series":[]}')
    val = await get_watchlist_data(db_session, "scan_results")
    assert json.loads(val)["series"] == []


@pytest.mark.asyncio
async def test_dashboard_layout_mobile_order_round_trip(db_session, admin_user):
    """``mobile_order`` survives the schema → JSON → DB → fetch cycle."""
    req = DashboardLayoutRequest(
        hidden=["statPlays"],
        positions={"activity": {"x": 0, "y": 0, "w": 11, "h": 30}},
        v=22,
        mobile_order=["healthScore", "activity", "heatmap"],
    )

    await upsert_user_preferences(
        db_session, admin_user.id, dashboard_layout=json.dumps(req.model_dump())
    )
    row = await get_user_preferences(db_session, admin_user.id)

    payload = json.loads(row.dashboard_layout)
    assert payload["mobile_order"] == ["healthScore", "activity", "heatmap"]
    assert payload["hidden"] == ["statPlays"]


def test_dashboard_layout_request_rejects_unknown_field():
    """``extra="forbid"`` rejects rogue keys with 422."""
    with pytest.raises(ValidationError):
        DashboardLayoutRequest(
            hidden=[],
            positions={},
            v=22,
            mobile_order=None,
            unknown_field="oops",
        )


@pytest.mark.asyncio
async def test_notification_channel(db_session):
    """get/set notification_channels."""
    val = await get_notification_channel(db_session, "discord")
    assert val == ""

    await set_notification_channel(
        db_session,
        "discord",
        '{"enabled":true,"webhooks":[{"url":"https://discord.com/api/webhooks/demo"}]}',
    )
    stored = (
        await db_session.execute(
            select(NotificationChannel.data).where(NotificationChannel.channel_key == "discord")
        )
    ).scalar_one()
    assert stored.startswith(ENCRYPTED_PREFIX)
    assert "discord.com/api/webhooks/demo" not in stored

    val = await get_notification_channel(db_session, "discord")
    assert json.loads(val)["enabled"] is True
