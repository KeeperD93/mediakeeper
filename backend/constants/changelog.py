"""Keys of the changelog markers kept in a user's preferences."""
from typing import Final

# The last Portal version whose changes the viewer opened.
PORTAL_SEEN_VERSION_KEY: Final[str] = "portal_changelog_seen_version"

# The client names the version it showed, and the name is stored as it comes.
SEEN_VERSION_MAX_CHARS: Final[int] = 32
