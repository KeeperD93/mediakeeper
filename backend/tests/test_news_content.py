"""The text of a news item: what is kept of its formatting, what an attack leaves, and how the
plain texts from before the editor still read."""
import html
import re
from urllib.parse import urlsplit

import pytest
from bleach.sanitizer import Cleaner

from constants.portal_content import (
    CONTENT_REQUIRED,
    CONTENT_TOO_LONG,
    NEWS_TEXT_MAX_CHARS,
)
from services.portal import strip_tags_and_trim
from services.portal._html_sanitize import sanitize_html
from services.portal.news_content import NewsInputError, clean_content, content_html


def published(raw: str) -> str:
    """What the members get of a text the editor sent."""
    return content_html(clean_content(raw))


@pytest.mark.parametrize("kept", [
    "<p>A <strong>bold</strong>, <em>slanted</em>, <u>underlined</u> and <s>struck</s> text</p>",
    "<h2>Big</h2><h3>Smaller</h3><p>Text</p>",
    '<p><span style="color: #f87171;">red</span></p>',
    '<p><span style="color: rgb(248, 113, 113); font-size: 1.35em;">red and large</span></p>',
    '<p><mark style="background-color: #fde68a;">marked</mark></p>',
    '<h2 style="text-align: center;">Middle</h2><p style="text-align: right;">Right</p>',
    "<ul><li><p>One</p></li><li><p>Two</p></li></ul>",
    '<ol start="3"><li><p>Three</p></li></ol>',
    "<blockquote><p>Quoted</p></blockquote>",
    "<p>One<br>Two</p><hr><pre><code>a  b</code></pre>",
    '<p><a href="/portal/requests">Requests</a> <a href="mailto:alice@example.test">Write</a></p>',
    "<p>1 &lt; 2 &amp; 3</p>",
])
def test_the_formatting_of_the_editor_is_published_as_written(kept):
    assert published(kept) == kept


def test_what_the_editor_sends_for_a_highlight_keeps_its_colour():
    sent = '<p><mark data-color="#fde68a" style="background-color: #fde68a; color: inherit">x</mark></p>'
    assert published(sent) == '<p><mark style="background-color: #fde68a;">x</mark></p>'


# Each one opens with a block, as the editor writes: the text goes through the filter.
ATTACKS = {
    "script": "<p>x</p><script>alert(1)</script>",
    "script never closed": "<p>x<script>alert(1)",
    "script in pieces": "<p>x<<script>script>alert(1)<</script>/script></p>",
    "script in capitals": "<p>x</p><SCRIPT SRC=//spy.test/x.js></SCRIPT>",
    "handler": '<p onclick="alert(1)" onmouseover=alert(1)>x</p>',
    "handler after a slash": "<p/onclick=alert(1)>x</p>",
    "svg": "<p>x</p><svg onload=alert(1)><a xlink:href='javascript:alert(1)'>y</a></svg>",
    "math": '<p>x</p><math><mtext><mglyph><style><img src onerror="alert(1)"></style></mglyph></math>',
    "javascript": '<p><a href="javascript:alert(1)">x</a></p>',
    "javascript spaced": '<p><a href=" java\nscript:alert(1)">x</a></p>',
    "javascript encoded": '<p><a href="&#106;avascript:alert(1)">x</a></p>',
    "data": '<p><a href="data:text/html,<script>alert(1)</script>">x</a></p>',
    "iframe": '<p>x</p><iframe src="https://spy.test"></iframe><object data="//spy.test"></object>',
    "form": '<p>x</p><form action="https://spy.test"><input name="password"><button>y</button></form>',
    "page": '<p>x</p><meta http-equiv="refresh" content="0;url=//spy.test"><base href="//spy.test">',
    "stylesheet": '<p>x</p><style>p{position:fixed}</style><link rel="stylesheet" href="//spy.test">',
    "over the page": '<p style="position:fixed;inset:0;z-index:99999;width:100vw;margin:-99px">x</p>',
    "styles of the portal": '<p class="dd-overlay" id="app">x</p>',
    "styles of the portal on a link": '<p><a class="dd-overlay" id="app" style="inset:0" title="y">x</a></p>',
    "giant letters": '<p><span style="font-size: 900em">x</span><span style="font-size:99vw">y</span></p>',
    "moving": '<p style="transform:scale(99);animation:x 1s">x</p>',
    "picture": '<p>x<img src="https://spy.test/a.gif" srcset="https://spy.test/b.gif 2x"></p>',
    "picture element": '<p>x<picture><source srcset="https://spy.test/c"><img src="//spy.test/d"></picture></p>',
    "picture of a style": '<p style="background-color: url(https://spy.test/e)">x</p>',
    "pictures of other styles": (
        '<p style="background:url(//spy.test/f);background-image:url(//spy.test/g);'
        'list-style-image:url(//spy.test/h);color:url(//spy.test/i)">x</p>'
    ),
    "picture on an allowed host": '<p>x<img src="https://i.imgur.com/test.png"></p>',
    "video": '<p>x</p><video poster="//spy.test/j"><source src="//spy.test/k"></video><audio src="//spy.test/l">',
    "comment": "<p>x</p><!--[if IE]><script>alert(1)</script><![endif]-->",
    "badly nested": "<p>x<strong><em>y</strong>z</em><ul><li><p>a</ul><blockquote>",
}

_TAG = re.compile(r"<(/?)([a-z0-9]+)([^<>]*)>")
_KEPT_TAGS = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "br", "hr", "blockquote", "pre",
    "code", "strong", "em", "u", "s", "mark", "span", "a",
}


@pytest.mark.parametrize("raw", ATTACKS.values(), ids=ATTACKS.keys())
def test_an_attack_leaves_its_words_and_nothing_else(raw):
    left = published(raw)

    assert re.match(r'<p(?: style="")?>(?:<a>|<span style="">)?x', left)
    opened = []
    for closing, name, attributes in _TAG.findall(left):
        assert name in _KEPT_TAGS
        assert attributes in ("", ' style=""')  # nothing any of these asked for
        if closing:
            assert opened.pop() == name
        elif name not in ("br", "hr"):
            opened.append(name)
    assert opened == []  # whatever was left open is closed: the rest of the page is safe
    assert "<" not in _TAG.sub("", left)


@pytest.mark.parametrize("name", [name for name in ATTACKS if name.startswith("picture")])
def test_no_picture_of_a_text_is_ever_fetched(name):
    left = published(ATTACKS[name])
    for trace in ("<img", "<picture", "<source", "srcset", "url(", "spy.test", "imgur"):
        assert trace not in left


def test_the_words_around_a_picture_stay():
    sent = '<p>Before <img src="https://spy.test/a.gif" alt="hidden"><strong>after</strong></p><p>Next</p>'
    assert published(sent) == "<p>Before <strong>after</strong></p><p>Next</p>"


def test_a_help_article_keeps_its_pictures_and_its_tables():
    article = (
        '<p class="note" id="top"><img src="https://i.imgur.com/test.png" alt="Steps"></p>'
        "<table><tbody><tr><td>1</td></tr></tbody></table>"
    )
    assert sanitize_html(article) == article


def test_an_address_spelt_to_be_read_twice_leads_nowhere():
    left = published('<p><a href="java&Tab;script&colon;alert(1)">x</a></p>')
    address = html.unescape(re.search(r'href="([^"]*)"', left)[1])
    assert urlsplit(address).scheme == ""


def test_a_link_opened_elsewhere_gives_nothing_back():
    left = published('<p><a href="https://example.test" target="_blank" onclick="x()">y</a></p>')
    assert left == '<p><a href="https://example.test" target="_blank" rel="noopener noreferrer">y</a></p>'


@pytest.mark.parametrize("raw", ["<p></p>", "<p>  </p><p><br></p>", "   ", "<b></b>", "<p><img src=x></p>"])
def test_a_text_that_says_nothing_is_refused(raw):
    with pytest.raises(NewsInputError) as refused:
        clean_content(raw)
    assert refused.value.code == CONTENT_REQUIRED


def test_the_length_counts_the_words_and_not_their_formatting():
    word = '<span style="color: #f87171;"><strong>&amp;</strong></span>'
    limit = f"<p>{word * 1_000}{'a' * (NEWS_TEXT_MAX_CHARS - 1_000)}</p>"
    assert len(limit) > 5 * NEWS_TEXT_MAX_CHARS
    clean_content(limit)
    clean_content("a" * NEWS_TEXT_MAX_CHARS)
    # Nor what keeps the paragraphs apart once stored: saved again untouched, it still fits.
    paragraphs = clean_content(f"<p>{'a' * 100}</p>" * (NEWS_TEXT_MAX_CHARS // 100))
    assert clean_content(paragraphs) == paragraphs
    for too_long in (limit.replace("</p>", "a</p>"), "a" * (NEWS_TEXT_MAX_CHARS + 1)):
        with pytest.raises(NewsInputError) as refused:
            clean_content(too_long)
        assert refused.value.code == CONTENT_TOO_LONG


def plain(text: str) -> str:
    """A text the version before the editor stored: every tag out, both ends trimmed."""
    return strip_tags_and_trim(text, 10_000)


@pytest.mark.parametrize(("text", "shown"), [
    ("One paragraph.", "<p>One paragraph.</p>"),
    ("First.\n\nSecond.", "<p>First.</p><p>Second.</p>"),
    ("First.\r\n \r\nSecond.", "<p>First.</p><p>Second.</p>"),
    # A single line break used to be lost as soon as the text had a blank line.
    ("Hello,\n\n- one\n- two\n\nBye", "<p>Hello,</p><p>- one<br>- two</p><p>Bye</p>"),
    ("Hello\n- one\r\n- two", "<p>Hello</p><p>- one</p><p>- two</p>"),
    ("a < b & c <3 &amp; <p", "<p>a &lt; b &amp; c &lt;3 &amp;amp; &lt;p</p>"),
    ("<p not closed\n\n<h2 neither", "<p>&lt;p not closed</p><p>&lt;h2 neither</p>"),
    ("<3 <3", "<p>&lt;3 &lt;3</p>"),
])
def test_a_plain_text_reads_as_it_was_written(text, shown):
    stored = plain(text)
    assert content_html(stored) == shown
    # The page of a tab opened before the update still sends plain text: it is stored as ever.
    assert clean_content(text) == stored


@pytest.mark.parametrize("nested", ["<<b>p>x", "<<b>p><<script>script>alert(1)<</script>/script>"])
def test_what_the_old_cleaning_could_leave_is_filtered_when_read(nested):
    """Tags nested on purpose came out of it whole: such a row passes for a formatted one."""
    stored = plain(nested)
    assert stored.startswith("<p>")
    assert content_html(stored) in ("<p>x</p>", "<p></p>")


def test_a_row_nobody_filtered_is_filtered_when_read():
    """A backup restored, or a row written by hand."""
    assert content_html('<p onclick="x()">y<img src="//spy.test"></p>') == "<p>y</p>"


@pytest.mark.parametrize("sent", [
    "<h2>Happy new year</h2><p>Hello <strong>everyone</strong></p><ul><li><p>One</p></li></ul>",
    "<p>One</p><p></p><p>Two</p>",
    "<hr><p>x</p>",
    "<P>x</P>",
])
def test_what_is_stored_is_always_read_as_formatted_and_settled(sent):
    stored = clean_content(sent)
    assert content_html(stored).lower() == sent.lower()
    assert clean_content(content_html(stored)) == clean_content(stored) == stored


def test_the_version_before_the_editor_still_tells_its_paragraphs_apart():
    """It splits a text on its blank lines, and would show the tags on a single line."""
    the_list = "<ul><li><p>a</p></li><li><p>b</p></li></ul>"
    stored = clean_content(f"<h2>Title</h2><p>One</p>{the_list}<p>Two</p>")
    assert re.split(r"\n\s*\n", stored) == ["<h2>Title</h2>", "<p>One</p>", the_list, "<p>Two</p>"]


def test_an_unchanged_text_is_filtered_once(monkeypatch):
    calls = []
    monkeypatch.setattr(Cleaner, "clean", lambda self, text: calls.append(text) or text)
    content_html.cache_clear()
    for _ in range(3):
        content_html("<p>The same for every member</p>")
    assert len(calls) == 1
    content_html.cache_clear()
