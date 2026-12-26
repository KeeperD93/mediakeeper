"""Text that comes from outside, made safe to put in the log."""
import re

# Control characters, line separators and changes of writing direction.
_NOT_FOR_ONE_LINE = re.compile("[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]")


def one_line(text: str, max_chars: int = 200) -> str:
    """Cap ``text`` and blank what would forge a log line or act on the terminal
    that shows it."""
    return _NOT_FOR_ONE_LINE.sub(" ", text[:max_chars])


def failure(exc: Exception, *, hide: str = "") -> str:
    """Why a call to the outside failed: its kind, then its words, without which a clock, a
    certificate and a firewall all look the same. ``hide``: what they must not repeat."""
    said = str(exc).replace(hide, "…") if hide else str(exc)
    return f"{type(exc).__name__} {one_line(said)}"
