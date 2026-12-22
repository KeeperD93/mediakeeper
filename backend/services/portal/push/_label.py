"""A short, readable name for a device, read from what its browser announces.

The person sees it in their device list, so it has to tell two of their own
browsers apart. It is a pair of proper names, never a translated sentence: it
stays as the browser reports it.
"""
from typing import Final

# Order matters: a Chromium browser announces "Chrome" too, and every browser of
# an iPhone "Safari", so its own marker has to be found first.
_BROWSERS: Final[tuple[tuple[str, str], ...]] = (
    ("Edg/", "Edge"),
    ("EdgA/", "Edge"),
    ("EdgiOS/", "Edge"),
    ("OPR/", "Opera"),
    ("SamsungBrowser", "Samsung Internet"),
    ("Firefox/", "Firefox"),
    ("FxiOS/", "Firefox"),
    ("CriOS/", "Chrome"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)
_SYSTEMS: Final[tuple[tuple[str, str], ...]] = (
    ("Windows", "Windows"),
    ("Android", "Android"),
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Mac OS X", "Mac"),
    ("Linux", "Linux"),
)
MAX_LENGTH: Final[int] = 120


def device_label(user_agent: str | None) -> str | None:
    """``"Chrome · Windows"``, one of the two, or ``None`` when neither shows."""
    if not user_agent:
        return None
    found = [name for marker, name in _BROWSERS if marker in user_agent]
    system = next((name for marker, name in _SYSTEMS if marker in user_agent), None)
    parts = [part for part in (found[0] if found else None, system) if part]
    return " · ".join(parts)[:MAX_LENGTH] or None
