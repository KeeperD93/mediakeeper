"""What people write in a poll, made fit to be kept, then shown as plain text."""
import re
import unicodedata

from services.portal import strip_tags_and_trim
from services.portal.display_name_text import shows_something

# Control characters, which PostgreSQL may refuse, and the marks that turn the direction of the
# writing round: they would drag along the name shown next to the text.
_UNWANTED = dict.fromkeys([
    *range(0x00, 0x09), *range(0x0B, 0x20), *range(0x7F, 0xA0), *range(0x202A, 0x202F), *range(0x2066, 0x206A),
])


def clean_text(raw: str | None, max_chars: int) -> str:
    """``raw`` with single spaces and no empty line; empty when nothing of it can be seen. An accent
    typed apart joins its letter, or two answers that read the same would be told apart."""
    text = re.sub(r"\r\n?", "\n", unicodedata.normalize("NFC", raw or "")).translate(_UNWANTED)
    text = re.sub(r"[^\S\n]+", " ", strip_tags_and_trim(text, max_chars))
    text = re.sub(r" ?\n[ \n]*", "\n", text).strip()
    return text if shows_something(text) else ""


def clean_line(raw: str | None, max_chars: int) -> str:
    """The same on one line."""
    return clean_text(raw, max_chars).replace("\n", " ")
