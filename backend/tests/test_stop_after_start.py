"""The application stops right after it started, while a task of the start is still at work."""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from core import app_startup
from services import file_gestures

pytestmark = pytest.mark.asyncio


async def test_the_database_closes_after_the_task_that_was_cut_short(monkeypatch, db_session):
    """Cut short, it still has its connection to give back: the database would wait for it, for ever at times."""
    order, begun = [], asyncio.Event()

    async def settle(_copies):
        begun.set()
        try:
            await asyncio.sleep(60)
        finally:
            await asyncio.sleep(0.05)
            order.append("connection given back")

    for step in ("init_clients", "init_db", "apply_runtime_settings", "prime_watchlist_cache", "close_clients"):
        monkeypatch.setattr(app_startup, step, AsyncMock())
    for step in (
        "services.portal.achievements.seed_achievements", "services.portal.help_seed.ensure_seed",
        "services.portal.image_cache.refresh_enabled_flag", "services.portal.dns_cache.refresh_from_settings",
    ):
        monkeypatch.setattr(step, AsyncMock())
    monkeypatch.setattr("services.media_manager.clear_interrupted_copies", lambda: [])
    monkeypatch.setattr(app_startup, "is_db_ready", lambda: True)
    monkeypatch.setattr(app_startup, "rotate_logs_if_needed", lambda: None)
    monkeypatch.setattr(app_startup, "_PROCESS_ROLE", "web")
    monkeypatch.setattr("core.database.AsyncSessionLocal", MagicMock(return_value=db_session))
    monkeypatch.setattr(file_gestures, "settle_interrupted", settle)
    monkeypatch.setattr(app_startup, "engine", MagicMock(dispose=AsyncMock(side_effect=lambda: order.append("database closed"))))

    async with app_startup.lifespan(None):
        await asyncio.wait_for(begun.wait(), 5)
    assert order == ["connection given back", "database closed"]
