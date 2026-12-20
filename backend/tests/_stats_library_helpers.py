"""Stand-in media server and history rows for the library-name tests.

Shared by the three files next door: the resolution chain, the two Emby queries it
makes, and the repair routine that replays it over stored rows.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock

from models.playback_stats import PlaybackSession

RESOLVER = "services.stats_collector._resolver._resolve_library_name"
GET_CLIENT = "services.stats_collector._resolver.get_internal_client"


def _fake_client(ancestors):
    """Stand-in Emby HTTP client whose /Ancestors call returns ``ancestors``."""
    res = SimpleNamespace(status_code=200, json=lambda: ancestors)
    return SimpleNamespace(get=AsyncMock(return_value=res))


def _session(session_key, item_id, library_name):
    return PlaybackSession(
        session_key=session_key,
        user_id="u1",
        user_name="User One",
        item_id=item_id,
        item_name="An Item",
        item_type="Movie",
        library_name=library_name,
    )
