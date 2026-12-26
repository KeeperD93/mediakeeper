"""An installation about to be recalculated for good: closed, on its clock, with a past to put right (fictitious data)."""
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, text, update

from constants.full_recalc import RECALC_AWAITED_KEY
from models.playback_stats import PlaybackCompletion
from models.portal.achievement import UserAchievement
from models.portal.audit import AdminAuditLog
from models.portal.full_recalc_undo import FullRecalcUndo
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.backup.create import BackupResult
from services.portal.full_recalc import (
    Asked,
    _apply,
    apply_full_recalc,
    plan_all,
    undo_full_recalc,
)
from services.portal.xp import level_from_xp
from services.settings import get_setting, set_setting
from tests._full_recalc_helpers import (
    DAY,
    UPDATED,
    WON,
    earn,
    hold,
    two_players,
    user_of,
)
from tests._postgres_database import POSTGRES
from tests._trophy_loss_helpers import watch
from tests._zone_correction_helpers import save_zone

ARCHIVE = "mediakeeper_backup_20260615_120000_full_recalc.zip"
ADMIN = Asked(999, "203.0.113.7", "Test Browser")
TITLE = "portal.titles.projectionist"
# When the tenth film of Alice was over, and when the first one began.
TENTH, FIRST = datetime(2026, 3, 19, 13, tzinfo=UTC), datetime(2026, 3, 10, 12, tzinfo=UTC)


async def closed_portal(db, is_closed: bool = True) -> None:
    await set_setting(db, "maintenance.enabled", "true" if is_closed else "false")


async def a_past_to_put_right(db) -> dict[str, int]:
    """Alice watched ten films to the end, paid by the former rule. She holds the fifth tier of the films, that she wears,
    and since the update a trophy of her first day, paid twice its worth. Bob holds one that nothing can tell of."""
    ids = await two_players(db)
    alice, bob = ids["alice"], ids["bob"]
    await watch(db, await user_of(db, "alice"), *range(10), reference="{item}:{day}")
    await db.execute(update(PlaybackCompletion).values(exclusive_seconds=3600))
    await hold(db, alice, "movie_buff_5", WON, xp=1000)
    await hold(db, alice, "secret_first_play", UPDATED + DAY, xp=80)
    for user_id, action, reference, xp in (
        (alice, "daily_login", "2026-03-10", 10), (alice, "poll_answered", "poll:1", 100), (alice, "admin_grant", "a gift", 300),
        (alice, "request_created", "movie:12345", 5), (alice, "surprise_used", "2026-03-10T12:00:00Z", 0),
    ):
        await earn(db, user_id, action, reference, xp, FIRST)
    await hold(db, bob, "season_binge_1", WON)
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == alice))
    profile.xp += 400 + 2000  # the films, and what came before the ledger
    profile.level = level_from_xp(profile.xp)
    profile.selected_title, profile.selected_badges = TITLE, ["movie_buff_5", "secret_first_play"]
    await db.commit()
    await save_zone(db, saved_at=UPDATED - 300 * DAY)
    await closed_portal(db)
    return ids


def with_backups(monkeypatch) -> tuple[list[str], list[str]]:
    """The labels of the backups made; a part named in the second list is missing from them. On SQLite, whose
    database is of one connection, the plan is made here too."""
    made: list[str] = []
    failed: list[str] = []

    async def fake_backup(db, label=""):
        made.append(label)
        return BackupResult(Path(ARCHIVE), tuple(failed))

    monkeypatch.setattr(_apply, "create_backup", fake_backup)
    return made, failed


def planned_here(monkeypatch, db) -> None:
    if not POSTGRES:
        async def here(as_of, **options):
            return await plan_all(db, as_of, **options)

        monkeypatch.setattr(_apply, "plan_apart", here)


async def apply(db, as_of: datetime | None = None, **options) -> dict:
    """What was just simulated is applied."""
    as_of = as_of or datetime.now(UTC)
    plan = options.pop("plan", None) or (await plan_all(db, as_of)).fingerprint
    applied = await apply_full_recalc(db, as_of=as_of, plan=plan, asked=ADMIN, **options)
    db.expire_all()
    return applied


async def undo(db, applied: dict) -> dict:
    undone = await undo_full_recalc(db, as_of=datetime.fromisoformat(applied["as_of"]), asked=ADMIN)
    db.expire_all()
    return undone


async def trophy_of(db, user_id: int, trophy_id: str) -> UserAchievement | None:
    return await db.scalar(select(UserAchievement).where(UserAchievement.user_id == user_id, UserAchievement.achievement_id == trophy_id))


async def everything(db) -> dict[str, list]:
    """All that an application may write, but for the journal."""
    await db.rollback()
    kept = {
        "user_achievements": "id, user_id, achievement_id, progress, unlocked, unlocked_at, notified, window_due",
        "xp_ledger": "id, user_id, action, reference, xp, created_at",
        "user_profiles": "user_id, xp, level, selected_title, avatar_effect, CAST(selected_badges AS TEXT)",
        "settings": "key, value", "mk_notifications": "id, user_id, type", "full_recalc_undo": "user_id, as_of",
    }
    return {table: (await db.execute(text(f"SELECT {columns} FROM {table} ORDER BY 1"))).all() for table, columns in kept.items()}  # noqa: S608 -- the names above


async def journal(db, action: str) -> list[AdminAuditLog]:
    return list(await db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == action).order_by(AdminAuditLog.id)))


async def ledger_of(db, user_id: int) -> dict[tuple[str, str], tuple[int, datetime]]:
    rows = await db.execute(select(XpLedger.action, XpLedger.reference, XpLedger.xp, XpLedger.created_at).where(XpLedger.user_id == user_id))
    return {(action, reference): (xp, at.replace(tzinfo=at.tzinfo or UTC)) for action, reference, xp, at in rows}


async def is_awaited(db) -> bool:
    return bool(await get_setting(db, RECALC_AWAITED_KEY))


async def copy_of(db, user_id: int) -> FullRecalcUndo | None:
    return await db.scalar(select(FullRecalcUndo).where(FullRecalcUndo.user_id == user_id))
