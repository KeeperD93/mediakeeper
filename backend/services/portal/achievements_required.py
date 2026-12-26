"""What it takes to hold them all: one list for the Masters, the Ultimate Collector and the percentage.

Two trophies can be earned and hold nothing back: "The Whole Thing", out of reach on a large library,
and the ten years of Senior. Who has nobody else in the ranking is not asked for anything that takes one
either, nor is anybody for what the installation has nothing of, unless they hold it already. The Master
then left without any trophy to ask for, and the tiers of Collector above all that is left, go with them.
"""
import json
from collections.abc import Collection, Set
from datetime import datetime

from sqlalchemy import exists, not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.achievements import LACKING_KEY
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal._leaderboard_helpers import LEFT_OUT_OF_RANKING
from services.portal.achievement_defs import (
    ACHIEVEMENT_DEFS,
    META_TARGET_CATEGORY,
    SECONDARY_CATEGORIES,
)
from services.portal.achievement_defs_constants import (
    NEEDS_SOME_OF,
    NEEDS_SOMEBODY_ELSE,
    NEVER_REQUIRED,
    PLACEHOLDER_IDS,
)
from services.portal.xp import ACTIVITY_XP_ACTIONS, EARNING_ACCOUNT
from services.settings import get_setting

COLLECTOR = "achievements_unlocked"
ULTIMATE = "secret_ultimate_collector"
# Asks for every tier of Collector, as the Ultimate Collector does: neither can count towards one.
_MASTER_OF_PROFILE = "meta_master_profile"
_COLLECTOR_TIERS = {d["id"]: d["threshold"] for d in ACHIEVEMENT_DEFS if d["condition_type"] == COLLECTOR}


def trophies_of(category: str) -> list[str]:
    """Every trophy shown under ``category``, its own or, for a secret, its second one. The Ultimate
    Collector asks for the Masters: none of them can ask for it."""
    return [
        d["id"] for d in ACHIEVEMENT_DEFS
        if d["id"] != ULTIMATE and category in (d["category"], SECONDARY_CATEGORIES.get(d["id"]))
    ]


def required_trophies(alone: bool, lacking: Set[str] = frozenset(), held: Set[str] = frozenset()) -> frozenset[str]:
    """Those the hundred percent is made of, the Ultimate Collector included. ``lacking``: what the installation
    has nothing of (``NEEDS_SOME_OF``), that only those ``held`` are kept of."""
    impossible = frozenset().union(*(NEEDS_SOME_OF[kind] for kind in lacking)) - held
    left_out = NEVER_REQUIRED | PLACEHOLDER_IDS | (NEEDS_SOMEBODY_ELSE if alone else frozenset()) | impossible
    required = frozenset(d["id"] for d in ACHIEVEMENT_DEFS) - left_out
    required -= {
        master for master, category in META_TARGET_CATEGORY.items() if required.isdisjoint(trophies_of(category))
    }
    others = len(required - {ULTIMATE, _MASTER_OF_PROFILE})
    return required - {
        tier for tier, asked in _COLLECTOR_TIERS.items()
        if tier not in held and asked > others - sum(above >= asked for above in _COLLECTOR_TIERS.values())
    }


def asked_by(trophy_id: str, required: frozenset[str]) -> frozenset[str]:
    """The trophies a Master, or the Ultimate Collector, is made of; none for any other trophy."""
    if trophy_id == ULTIMATE:
        return required - {ULTIMATE}
    category = META_TARGET_CATEGORY.get(trophy_id)
    return required.intersection(trophies_of(category)) if category else frozenset()


def master_thresholds(required: frozenset[str]) -> dict[str, int]:
    """How many trophies each Master asks for. One left without any is out of reach, not given away."""
    return {master: max(1, len(asked_by(master, required))) for master in META_TARGET_CATEGORY}


def threshold_of(trophy, thresholds: dict[str, int]) -> int:
    """What a trophy of the database asks for: the seed sized the Masters for who played then."""
    return thresholds.get(trophy.id) or trophy.threshold


async def load_ranked_players(
    db: AsyncSession, doing: Collection[str] | None = ACTIVITY_XP_ACTIONS, until: datetime | None = None,
) -> frozenset[int]:
    """Whom the ranking shows. Somebody seen on the media server and never let in, whose profile is
    private, or who never did anything it counts, gives nobody a rank. ``doing``: what they have to have
    earned XP by, ``None`` for whom it would show if they had; ``until``: before what moment, any by default."""
    could = select(User.id).join(UserProfile, UserProfile.user_id == User.id).where(EARNING_ACCOUNT, not_(LEFT_OUT_OF_RANKING))
    if doing is not None:
        by_then = [XpLedger.created_at <= until] if until else []
        could = could.where(exists().where(XpLedger.user_id == User.id, XpLedger.action.in_(doing), *by_then))
    return frozenset(await db.scalars(could))


async def load_lacking(db: AsyncSession) -> frozenset[str]:
    """What ``trophies_lacking`` said last. Nothing before it ever did: everything is asked for then."""
    return frozenset(json.loads(await get_setting(db, LACKING_KEY) or "[]")).intersection(NEEDS_SOME_OF)


def required_of(player_id: int, ranked: Set[int], lacking: Set[str], held: Set[str]) -> frozenset[str]:
    """What this player is asked for. Only the others count: going private sends none of them away."""
    return required_trophies(ranked <= {player_id}, lacking, held)


async def load_required_trophies(db: AsyncSession, player_id: int | None = None) -> frozenset[str]:
    """What this player is asked for, or the only one here when none is named."""
    ranked, lacking = await load_ranked_players(db), await load_lacking(db)
    if player_id is None:
        return required_trophies(len(ranked) <= 1, lacking)
    held = frozenset(await db.scalars(select(UserAchievement.achievement_id).where(
        UserAchievement.user_id == player_id, UserAchievement.unlocked.is_(True),
    ))) if lacking else frozenset()
    return required_of(player_id, ranked, lacking, held)
