"""What it takes to hold them all: one list for the Masters, the Ultimate Collector and the percentage.

Two trophies can be earned and hold nothing back: "The Whole Thing", out of reach on a large library,
and the ten years of Senior. Who has nobody else in the ranking is not asked for anything that takes one
either, nor for the Master then left without any trophy to ask for.
"""
from collections.abc import Set

from sqlalchemy import exists, not_, select
from sqlalchemy.ext.asyncio import AsyncSession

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
    NEEDS_SOMEBODY_ELSE,
    NEVER_REQUIRED,
    PLACEHOLDER_IDS,
)
from services.portal.xp import ACTIVITY_XP_ACTIONS, EARNING_ACCOUNT

ULTIMATE = "secret_ultimate_collector"


def trophies_of(category: str) -> list[str]:
    """Every trophy shown under ``category``, its own or, for a secret, its second one. The Ultimate
    Collector asks for the Masters: none of them can ask for it."""
    return [
        d["id"] for d in ACHIEVEMENT_DEFS
        if d["id"] != ULTIMATE and category in (d["category"], SECONDARY_CATEGORIES.get(d["id"]))
    ]


def required_trophies(alone: bool) -> frozenset[str]:
    """Those the hundred percent is made of, the Ultimate Collector included."""
    left_out = NEVER_REQUIRED | PLACEHOLDER_IDS | (NEEDS_SOMEBODY_ELSE if alone else frozenset())
    required = frozenset(d["id"] for d in ACHIEVEMENT_DEFS) - left_out
    return required - {
        master for master, category in META_TARGET_CATEGORY.items() if required.isdisjoint(trophies_of(category))
    }


def master_thresholds(required: frozenset[str]) -> dict[str, int]:
    """How many trophies each Master asks for. One left without any is out of reach, not given away."""
    return {
        master: max(1, len(required.intersection(trophies_of(category))))
        for master, category in META_TARGET_CATEGORY.items()
    }


def threshold_of(trophy, thresholds: dict[str, int]) -> int:
    """What a trophy of the database asks for: the seed sized the Masters for who played then."""
    return thresholds.get(trophy.id) or trophy.threshold


async def load_ranked_players(db: AsyncSession) -> frozenset[int]:
    """Whom the ranking shows. Somebody seen on the media server and never let in, whose profile is
    private, or who never did anything it counts, gives nobody a rank."""
    return frozenset(await db.scalars(
        select(User.id).join(UserProfile, UserProfile.user_id == User.id)
        .where(EARNING_ACCOUNT, not_(LEFT_OUT_OF_RANKING), exists().where(
            XpLedger.user_id == User.id, XpLedger.action.in_(ACTIVITY_XP_ACTIONS),
        ))
    ))


def required_of(player_id: int, ranked: Set[int]) -> frozenset[str]:
    """What this player is asked for. Only the others count: going private sends none of them away."""
    return required_trophies(alone=ranked <= {player_id})


async def load_required_trophies(db: AsyncSession, player_id: int | None = None) -> frozenset[str]:
    """What this player is asked for, or the only one here when none is named."""
    ranked = await load_ranked_players(db)
    return required_trophies(alone=len(ranked) <= 1) if player_id is None else required_of(player_id, ranked)
