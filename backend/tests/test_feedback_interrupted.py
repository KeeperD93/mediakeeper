"""A report accepted while MediaKeeper stops: in no list any more, what the member wrote was lost."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core import app_startup
from models.portal.feedback_report import FeedbackReport
from services import feedback
from services.feedback import (
    list_feedback_reports,
    save_feedback_config,
    validate_feedback_report,
)

WEBHOOK = "https://discord.com/api/webhooks/123/abcDEF"


async def _report(db, status: str = "pending") -> int:
    report = FeedbackReport(type="Bug", title="Test report", description="It fails", platform="both", status=status)
    db.add(report)
    await db.commit()
    return report.id


async def _status(db, report_id: int) -> str | None:
    return await db.scalar(select(FeedbackReport.status).where(FeedbackReport.id == report_id))


@pytest.fixture
def startup(monkeypatch, db_session):
    """The startup of a process, its other steps stubbed."""
    for step in ("init_clients", "init_db", "apply_runtime_settings", "prime_watchlist_cache", "close_clients"):
        monkeypatch.setattr(app_startup, step, AsyncMock())
    for step in (
        "services.portal.achievements.seed_achievements", "services.portal.help_seed.ensure_seed",
        "services.portal.image_cache.refresh_enabled_flag", "services.portal.dns_cache.refresh_from_settings",
        "services.portal.adult_marks_cache.refresh_confirmed_marks", "services.file_gestures.settle_interrupted",
    ):
        monkeypatch.setattr(step, AsyncMock())
    monkeypatch.setattr("services.media_manager.clear_interrupted_copies", lambda: [])
    monkeypatch.setattr(app_startup, "is_db_ready", lambda: True)
    monkeypatch.setattr(app_startup, "rotate_logs_if_needed", lambda: None)
    monkeypatch.setattr(app_startup, "engine", MagicMock(dispose=AsyncMock()))
    monkeypatch.setattr(app_startup, "BackgroundTaskManager", MagicMock(return_value=AsyncMock()))
    monkeypatch.setattr("core.database.AsyncSessionLocal", async_sessionmaker(db_session.bind, class_=AsyncSession))

    async def start(role: str) -> None:
        monkeypatch.setattr(app_startup, "_PROCESS_ROLE", role)
        async with app_startup.lifespan(None):
            pass

    return start


@pytest.mark.parametrize("role, status", [("web", "pending"), ("combined", "pending"), ("worker", "sending")])
async def test_a_report_cut_while_it_was_sent_is_back_in_the_queue(db_session, startup, role, status):
    """Once the pages start. The tasks start on their own, while the pages may be sending one."""
    report_id = await _report(db_session, "sending")
    refused = await _report(db_session, "rejected")
    await startup(role)
    assert (await _status(db_session, report_id), await _status(db_session, refused)) == (status, "rejected")


async def test_it_can_then_be_accepted(db_session, startup, monkeypatch):
    monkeypatch.setattr(feedback, "send_discord_webhook", AsyncMock(return_value=True))
    await save_feedback_config(db_session, enabled=True, webhook_url=WEBHOOK)
    report_id = await _report(db_session, "sending")
    await startup("web")
    assert [report["id"] for report in await list_feedback_reports(db_session)] == [report_id]
    assert await validate_feedback_report(db_session, report_id) == "sent"
    assert await _status(db_session, report_id) is None


@pytest.mark.parametrize("step", ["get_feedback_config", "send_feedback_report", "tell_feedback_handled"])
async def test_an_error_on_the_way_gives_it_back_to_the_queue(db_session, monkeypatch, step):
    monkeypatch.setattr(feedback, "send_discord_webhook", AsyncMock(return_value=True))
    await save_feedback_config(db_session, enabled=True, webhook_url=WEBHOOK)
    report_id = await _report(db_session)
    monkeypatch.setattr(feedback, step, AsyncMock(side_effect=ValueError("broken")))
    with pytest.raises(ValueError, match="broken"):
        await validate_feedback_report(db_session, report_id)
    assert await _status(db_session, report_id) == "pending"
