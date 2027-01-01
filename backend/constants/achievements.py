"""Display status of a trophy in the portal achievement payloads, and what some trophies need.

The first mirrors ``TROPHY_STATUS`` in ``frontend/src/constants/achievements.ts`` — keep
the values in sync.
"""
from typing import Final

__all__ = [
    "LACKING_KEY",
    "NEEDS_4K",
    "NEEDS_SERIES",
    "NEEDS_TMDB",
    "TROPHY_STATUS_LOCKED",
    "TROPHY_STATUS_PROGRESS",
    "TROPHY_STATUS_SECRET",
    "TROPHY_STATUS_UNLOCKED",
]

TROPHY_STATUS_UNLOCKED: Final[str] = "unlocked"
TROPHY_STATUS_PROGRESS: Final[str] = "progress"
TROPHY_STATUS_LOCKED: Final[str] = "locked"
#: An unearned secret, whatever its progress: shown by name and icon only.
TROPHY_STATUS_SECRET: Final[str] = "secret"  # noqa: S105 -- trophy status, not a credential value

# What an installation can have nothing of: the setting holds those it lacks.
LACKING_KEY: Final[str] = "trophies.lacking"
NEEDS_SERIES: Final[str] = "series"
NEEDS_4K: Final[str] = "4k"
NEEDS_TMDB: Final[str] = "tmdb"
