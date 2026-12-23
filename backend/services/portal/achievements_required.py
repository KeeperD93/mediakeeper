"""What it takes to hold them all: one list for the Masters, the Ultimate Collector and the percentage.

Two trophies can be earned and hold nothing back: "The Whole Thing", out of reach on a large library,
and the ten years of Senior. Where the ranking shows a single player, nothing that takes somebody else
is asked for either, nor the Master then left without any trophy to ask for.
"""
from sqlalchemy import func, not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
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
from services.portal.xp import EARNING_ACCOUNT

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


async def load_required_trophies(db: AsyncSession) -> frozenset[str]:
    """``required_trophies`` here. Somebody seen on the media server and never let in, or whose profile
    is private, earns trophies of their own but gives nobody a rank."""
    players = await db.scalar(
        select(func.count(User.id)).join(UserProfile, UserProfile.user_id == User.id)
        .where(EARNING_ACCOUNT, not_(LEFT_OUT_OF_RANKING))
    )
    return required_trophies(alone=(players or 0) <= 1)
