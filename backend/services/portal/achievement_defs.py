"""
Achievement definitions facade — aggregates tiered families, secrets, and constants.

This module is the single public entry point for the achievement data layer.
The definitions themselves are split into three files to keep each under 300 lines:

  - achievement_defs_standard.py  — tiered families (Bronze → Mythique)
  - achievement_defs_secrets.py   — unique secrets (never stacked)
  - achievement_defs_constants.py — themes, titles, tier names, and the sets
    that decide what counts: secondary categories, placeholders, what is not
    asked for (read through achievements_required.py)

Consumers import from this file, not the split files, so the public API stays stable.
"""

from services.portal.achievement_defs_constants import (
    SECONDARY_CATEGORIES,
    SECRET_THEMES,
    TIER_NAMES,
    TITLE_REWARDS,
)
from services.portal.achievement_defs_meta import META_DEFS, META_TARGET_CATEGORY
from services.portal.achievement_defs_secrets import SECRET_DEFS
from services.portal.achievement_defs_standard import STANDARD_DEFS

ACHIEVEMENT_DEFS: list[dict] = STANDARD_DEFS + SECRET_DEFS + META_DEFS

__all__ = [
    "ACHIEVEMENT_DEFS",
    "META_DEFS",
    "META_TARGET_CATEGORY",
    "SECRET_THEMES",
    "SECONDARY_CATEGORIES",
    "TITLE_REWARDS",
    "TIER_NAMES",
]
