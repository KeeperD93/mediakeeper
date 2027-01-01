"""Shared definitions of what counts as watching.

Single source for the collector, the watch-time aggregates (admin and
profile) and the trophy checks, so they can never disagree on it.
"""

from datetime import timedelta

# Emby / Jellyfin positions and runtimes are counted in 100 ns ticks.
TICKS_PER_SECOND = 10_000_000

# Watch time and watched titles are a video notion: music and other media keep
# their per-title time but never count as the user's watching.
WATCH_ITEM_TYPES = frozenset({"Movie", "Episode"})

# Sittings older than this no longer add up to the same viewing.
COMPLETION_WINDOW = timedelta(days=30)

# Some players make Emby drop a paused session after about a minute: when the same Emby
# session plays again within this delay, it is the same viewing.
RESUME_WINDOW = timedelta(minutes=30)
# With nothing really played for this long, a play is closed at its last real second.
SILENCE_LIMIT = timedelta(minutes=30)

# What ``resolution`` says of a picture of 2 100 lines or more.
RESOLUTION_4K = "4K"

# Listened to, not watched: these never fill a day of watching.
AUDIO_ITEM_TYPES = frozenset({"Audio", "AudioBook"})

# Keys of a play's ``watched_by_hour``: the UTC hour its seconds were watched in.
WATCH_HOUR_KEY_FORMAT = "%Y-%m-%dT%H"

# History imported from another statistics tool keeps these session key prefixes;
# the collector never writes them. Under the first one, an episode bears the id of its series.
IMPORTED_BY_SERIES_PREFIX = "js_"
IMPORTED_SESSION_KEY_PREFIXES = (IMPORTED_BY_SERIES_PREFIX, "jsplugin_")
