"""Codes the Emby access layer reports when it cannot answer with real data."""
from __future__ import annotations

from typing import Final

EMBY_NOT_CONFIGURED: Final[str] = "emby_not_configured"
EMBY_UNREACHABLE: Final[str] = "emby_unreachable"
