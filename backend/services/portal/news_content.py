"""The text of a news item: what is kept of it, and the HTML it is shown as.

The editor of the administration writes HTML. The items older than that editor are plain
text, and no column says which is which: a formatted text always opens with the whole tag of
a block, the very thing the plain ones had taken out of them when they were saved.
"""
import html
import re
from functools import lru_cache
from html.parser import HTMLParser

from bleach.css_sanitizer import CSSSanitizer

from constants.portal_content import (
    CONTENT_REQUIRED,
    CONTENT_TOO_LONG,
    NEWS_HTML_MAX_CHARS,
    NEWS_TEXT_MAX_CHARS,
)
from core.errors import CodedError
from services.portal import strip_tags_and_trim
from services.portal._html_sanitize import allow_attribute, sanitize_html
from services.portal._html_tidy import HtmlRefused


class NewsInputError(CodedError, ValueError):
    """A rejected admin input; ``code`` is safe to send to the client."""


_HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
_BLOCKS = ("p", *_HEADINGS, "ul", "ol", "blockquote", "pre", "hr")
# Narrower than a help article: no picture, which would tell its host who reads the news,
# no class nor id, which would borrow the styles of the portal, no table.
_TAGS = frozenset({*_BLOCKS, "li", "br", "strong", "em", "u", "s", "mark", "code", "span", "a"})
_STYLED = frozenset({"p", *_HEADINGS, "span", "mark"})

_COLOR = re.compile(r"#[0-9a-f]{3,8}|rgba?\([\d\s.,%/]+\)", re.IGNORECASE)
# What each property may say: no address to fetch, no size that outgrows the card.
_STYLES = {
    "color": _COLOR,
    "background-color": _COLOR,
    "font-size": re.compile(r"(?:0\.[5-9]\d*|1(?:\.\d+)?|2)em"),
    "text-align": re.compile(r"left|center|right|justify"),
}

_OPENS_WITH_A_BLOCK = re.compile(rf"\s*<(?:{'|'.join(_BLOCKS)})(?:\s[^<>]*)?/?>", re.IGNORECASE)
_BETWEEN_BLOCKS = re.compile(r"(</(?:p|h[1-6]|ul|ol|blockquote|pre)>|<hr>)\s*(?=<[a-z])")
_BLANK_LINE = re.compile(r"\n\s*\n")


class _NewsStyles(CSSSanitizer):
    """Keeps a declaration for what it says, where the one it extends reads its name alone."""

    def sanitize_css(self, style: str) -> str:
        kept = []
        for declaration in super().sanitize_css(style).split(";"):
            name, _, value = (part.strip() for part in declaration.partition(":"))
            if name in _STYLES and _STYLES[name].fullmatch(value):
                kept.append(f"{name}: {value};")
        return " ".join(kept)


_NEWS_STYLES = _NewsStyles(allowed_css_properties=tuple(_STYLES))


def _allow_attribute(tag: str, name: str, value: str) -> bool:
    if tag == "a":
        return name in ("href", "target", "rel") and allow_attribute(tag, name, value)
    if tag == "ol" and name == "start":
        return value.isdecimal() and len(value) < 5
    return tag in _STYLED and name == "style"


def _filter(raw: str) -> str:
    """What a news item may say of its formatting, nothing between two blocks."""
    kept = sanitize_html(
        raw, tags=_TAGS, attributes=_allow_attribute, css_sanitizer=_NEWS_STYLES,
    )
    return _BETWEEN_BLOCKS.sub(r"\1", kept).strip()


def _is_formatted(text: str) -> bool:
    return _OPENS_WITH_A_BLOCK.match(text) is not None


class _Reader(HTMLParser):
    """What is left to read once the tags are gone: the length counts that alone."""

    def __init__(self) -> None:
        super().__init__()
        self.words = ""

    def handle_data(self, data: str) -> None:
        self.words += data


def _words(filtered: str) -> str:
    reader = _Reader()
    reader.feed(filtered)
    reader.close()
    return reader.words


def _paragraphs(text: str) -> str:
    """A plain text as it reads: paragraphs on its blank lines, or a line each without any."""
    text = text.replace("\r\n", "\n").strip()
    parts = _BLANK_LINE.split(text) if _BLANK_LINE.search(text) else text.split("\n")
    return "".join(
        f"<p>{html.escape(part.strip(), quote=False).replace(chr(10), '<br>')}</p>"
        for part in parts if part.strip()
    )


def clean_content(raw: str) -> str:
    """The text to store, its formatting filtered. A plain one loses its tags, as ever."""
    if _is_formatted(raw):
        kept = _filter(raw)
        words = _words(kept)
    else:
        kept = words = strip_tags_and_trim(raw, len(raw))
    if not words.strip():
        raise NewsInputError(CONTENT_REQUIRED)
    # The form takes back what it is given: a text the filter made heavier could not be saved again.
    if len(words) > NEWS_TEXT_MAX_CHARS or len(kept) > NEWS_HTML_MAX_CHARS:
        raise NewsInputError(CONTENT_TOO_LONG)
    # A version from before the editor shows the tags: a blank line keeps its paragraphs apart.
    return _BETWEEN_BLOCKS.sub(r"\1\n\n", kept)


@lru_cache(maxsize=128)
def content_html(stored: str) -> str:
    """The HTML a news item is shown as, whatever it was stored by.

    Filtered here too: what took the tags out of the plain texts could leave some, from tags
    nested on purpose, and a restored backup was filtered by nobody.
    """
    if not _is_formatted(stored):
        return _paragraphs(stored)
    try:
        return _filter(stored)
    except HtmlRefused:
        # Nobody filtered it on its way in: its words, rather than a page that fails for everyone.
        return _paragraphs(html.unescape(strip_tags_and_trim(stored, len(stored))))
