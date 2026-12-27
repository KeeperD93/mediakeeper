"""The trophies as an administrator reads them: every one of them, who holds each, how far one member is.

The definitions come from the code, not from the database: they show before the first check of anybody.
"""
from collections import Counter
from datetime import datetime

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.user import User
from services.portal._display_name import resolve_display_name
from services.portal.achievement_defs import (
    ACHIEVEMENT_DEFS,
    SECONDARY_CATEGORIES,
    TITLE_REWARDS,
)
from services.portal.achievements_rarity import load_rarity, rarity_name
from services.portal.achievements_required import (
    load_required_trophies,
    master_thresholds,
)
from services.portal.trophy_how_to import FINISHED_MEANS, how_to
from services.portal.trophy_rules import FINISHED
from services.portal.xp import EARNING_ACCOUNT, MIN_LEVEL

_IDS = frozenset(d["id"] for d in ACHIEVEMENT_DEFS)
# The tiers of one trophy bear one name.
_TIERS = Counter(d["name_key"] for d in ACHIEVEMENT_DEFS)


def _threshold(definition: dict, masters: dict[str, int]) -> int:
    """The one of a Master is a stand-in in its definition: it asks for what its category holds today."""
    return masters.get(definition["id"]) or definition["threshold"]


async def list_trophies(db: AsyncSession) -> dict:
    """The whole catalogue, with how many players hold each trophy."""
    masters = master_thresholds(await load_required_trophies(db))
    rarity = await load_rarity(db)
    return {
        "players": rarity.players,
        "finished_means": FINISHED_MEANS,
        "items": [
            {
                "id": d["id"],
                "name_key": d["name_key"],
                "description_key": d["description_key"],
                "icon": d["icon"],
                "category": d["category"],
                "secondary_category": SECONDARY_CATEGORIES.get(d["id"]),
                "tier": d["tier"],
                "tiers": _TIERS[d["name_key"]],
                "rarity": rarity_name(d["tier"]),
                "secret": d["secret"],
                "threshold": _threshold(d, masters),
                "xp_reward": d["xp_reward"],
                "title_reward": TITLE_REWARDS.get(d["id"]),
                "holders": rarity.holders.get(d["id"], 0),
                "rarity_pct": rarity.percent(d["id"]),
                "how_to": how_to(d),
                "forgets_series": d["condition_type"] in FINISHED,
            }
            for d in ACHIEVEMENT_DEFS
        ],
    }


async def list_holders(db: AsyncSession, achievement_id: str) -> list[dict] | None:
    """Every account that holds it, the last to get it first; ``None`` when no trophy bears this id.

    One the percentage leaves out is listed as well, not ``counted``: an administrator may have given it."""
    if achievement_id not in _IDS:
        return None
    rows = await db.execute(
        select(
            User.id, User.username, UserProfile.display_name, UserAchievement.unlocked_at,
            EARNING_ACCOUNT.label("counted"),
        )
        .select_from(UserAchievement)
        .join(User, User.id == UserAchievement.user_id)
        .outerjoin(UserProfile, UserProfile.user_id == User.id)
        .where(
            UserAchievement.achievement_id == achievement_id,
            UserAchievement.unlocked.is_(True),
            UserProfile.deleted_at.is_(None),
        )
        .order_by(UserAchievement.unlocked_at.desc().nulls_last(), User.id)
    )
    return [
        {
            "user_id": row.id,
            "username": row.username,
            "display_name": resolve_display_name(row.display_name or row.username, row.id),
            "unlocked_at": _iso(row.unlocked_at),
            "counted": bool(row.counted),
        }
        for row in rows
    ]


async def member_progress(db: AsyncSession, user_id: int) -> dict | None:
    """How far one member is on every trophy; ``None`` when there is no such account."""
    account = (await db.execute(
        select(UserProfile.xp, UserProfile.level, EARNING_ACCOUNT.label("earns"))
        .select_from(User)
        .outerjoin(UserProfile, UserProfile.user_id == User.id)
        .where(User.id == user_id)
    )).first()
    if account is None:
        return None
    rows = {row.achievement_id: row for row in await db.execute(
        select(
            UserAchievement.achievement_id, UserAchievement.unlocked,
            UserAchievement.unlocked_at, UserAchievement.progress,
        ).where(UserAchievement.user_id == user_id)
    )}
    masters = master_thresholds(await load_required_trophies(db, user_id))
    return {
        "xp": account.xp or 0,
        "level": account.level or MIN_LEVEL,
        "earns": bool(account.earns),
        "items": [_standing(d["id"], rows.get(d["id"]), _threshold(d, masters)) for d in ACHIEVEMENT_DEFS],
    }


def _standing(achievement_id: str, row: Row | None, threshold: int) -> dict:
    """What is earned stays whole: a threshold can move with a version."""
    earned = row if row and row.unlocked else None
    return {
        "id": achievement_id,
        "unlocked": earned is not None,
        "unlocked_at": _iso(earned.unlocked_at) if earned else None,
        "progress": threshold if earned else min(row.progress if row else 0, threshold),
        "threshold": threshold,
    }


def _iso(moment: datetime | None) -> str | None:
    known = to_utc(moment)
    return known.isoformat() if known else None
