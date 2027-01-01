"""The HTML filter reads what an editor writes, whatever its length, and refuses before it reads
it a long text that would grow on the way."""
import random

import pytest

from constants.portal_content import (
    CONTENT_TOO_LONG,
    CONTENT_UNREADABLE,
    NEWS_HTML_MAX_CHARS,
)
from models.portal.news import News
from services.portal._html_sanitize import sanitize_html
from services.portal._html_tidy import HtmlRefused
from services.portal.news_content import NewsInputError, clean_content, content_html
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._session_tokens import session_token

# Every block here is closed: only what each text says of itself stands between it and the parser.
BLOCKS = "<p>x</p>" * 300


def _in_a_block(trick: str) -> str:
    return f"<p>{trick * 50}</p>{BLOCKS}"


TANGLED = {
    "marks left open": _in_a_block('<em a="1">'),
    "marks opened around the blocks": f'<p>x</p><em a="1">{BLOCKS}</em>',
    "a long link left open": f'<p><a href="/{"x" * 3000}"></p>{BLOCKS}',
    "marks closed in the wrong order": _in_a_block("<em><strong>x</em></strong>"),
    "a mark closed in the next block": "<p><em>x</p><p></em></p>" * 100,
    "a rule inside a mark": _in_a_block("<em>x<hr>x</em>"),
    "marks closed in a comment": _in_a_block('<em a="1"><!--</em>-->'),
    "marks closed in an address": _in_a_block("""<em><a href='</em>'>x</a>"""),
    "marks closed in an address without quotes": _in_a_block("<em><a href=</em>>x</a>"),
    "marks closed in an instruction": _in_a_block('<em a="1"><?</em>>'),
    "marks closed by a name of another alphabet": _in_a_block("<mark><em></em></mar\u212a>"),
    "marks closed before a space that is none": _in_a_block('<em a="1"></em\v>'),
    "two hundred marks in one another": f"<p>{'<em>' * 200}x{'</em>' * 200}</p>",
    "two hundred blocks in one another": f"<p>x</p>{'<blockquote>' * 200}x{'</blockquote>' * 200}",
    "a tag with too many attributes": f"<p {' '.join(f'a{n}' for n in range(400))}>x</p>",
    "scripts left open": "<p>x</p>" + "<script>" * 200,
    "a style from a value to another": _in_a_block('<em a="<style>"></em><b a="</style>"></b>'),
    "a script from a value to another": _in_a_block('<em a="<SCRIPT >"></em><b a="</script >"></b>'),
    "a style in the letters of another alphabet": _in_a_block('<em a="<\u017ftyle>"></em><b a="</style>"></b>'),
    "styles in a value": f'<p>x</p><p a="{"<style>" * 200}">x</p>',
}


@pytest.mark.parametrize("raw", TANGLED.values(), ids=TANGLED.keys())
def test_a_text_made_to_grow_is_refused_before_it_is_read(raw, monkeypatch):
    monkeypatch.setattr("services.portal._html_sanitize.bleach.clean", lambda *a, **k: pytest.fail("read"))
    for read in (sanitize_html, clean_content):
        with pytest.raises(HtmlRefused) as refused:
            read(raw)
        assert refused.value.code == CONTENT_UNREADABLE


def test_brackets_without_end_in_a_style_are_refused_however_short():
    with pytest.raises(HtmlRefused):
        sanitize_html(f"<p style=\"color: {'(' * 900}\">x</p>")


def test_a_short_text_is_read_however_it_is_written():
    assert sanitize_html("<P>a < b <em>c<p title=x>d") == "<p>a &lt; b <em>c</em></p><p><em>d</em></p>"


ARTICLE = (
    "<h2 style=\"text-align: center;\">Title</h2>"
    "<p>A <strong>bold <em>word</em></strong>, a <a href=\"/portal?a=1&amp;b=2\">link</a>,<br>1 &lt; 2</p>"
    "<ul><li><p>One</p><ol start=\"3\"><li><p>Two</p></li></ol></li></ul><hr>"
    "<blockquote><p><mark style=\"background-color: #fde68a;\">Quoted</mark></p></blockquote>"
    "<table style=\"min-width: 50px;\"><colgroup><col style=\"min-width: 25px;\"><col></colgroup><tbody>"
    "<tr><th colspan=\"1\" rowspan=\"1\"><p>k</p></th><td><p>v</p></td></tr></tbody></table>"
    "<p><img src=\"https://i.imgur.com/test.png\" alt='say \"hi\"'></p><pre><code>a\n  b</code></pre><p></p>"
)


def test_what_an_editor_writes_is_read_whatever_its_length():
    once = sanitize_html(ARTICLE)
    for shown in ("<strong>bold <em>word</em></strong>", "<table>", "<img src=", "<code>a\n  b</code>"):
        assert shown in once
    assert sanitize_html(ARTICLE * 100) == once * 100
    assert sanitize_html(once * 100) == once * 100


def test_a_text_cut_anywhere_is_still_read():
    """The donation message is: what its limit leaves of it may end in the middle of a tag."""
    text = ARTICLE * 3
    for end in range(len(ARTICLE) * 2, len(text)):
        sanitize_html(text[:end])


def test_a_tidy_text_never_grows_by_much():
    drawn = random.Random(12345)

    def block(depth: int) -> str:
        name = drawn.choice(("p", "h2", "h3", "blockquote", "ul", "li", "table", "tr", "td", "pre", "div"))
        inner = [block(depth + 1) if depth < 6 and drawn.random() < 0.5 else mark(0) for _ in range(drawn.randint(0, 3))]
        return f"<{name}>{''.join(inner)}</{name}>"

    def mark(depth: int) -> str:
        if depth > 5 or drawn.random() < 0.3:
            return drawn.choice(("x", "<br>", "x y "))
        name = drawn.choice(("a", "em", "strong", "s", "u", "code", "span", "mark", "b"))
        inner = "".join(mark(depth + 1) for _ in range(drawn.randint(0, 3)))
        return f"<{name} title=\"{drawn.randint(1, 9) * 'long '}\">{inner}</{name}>"

    for _ in range(150):
        raw = ""
        while len(raw) < 1_500:
            raw += block(0)
        assert len(sanitize_html(raw, attributes=lambda *_: True)) < 3 * len(raw)


def test_a_news_item_the_filter_makes_too_heavy_to_be_saved_again_is_refused():
    links = f"<p>{'<a target="_blank">x</a>' * 4_000}</p>"
    assert len(links) < NEWS_HTML_MAX_CHARS
    with pytest.raises(NewsInputError) as refused:
        clean_content(links)
    assert refused.value.code == CONTENT_TOO_LONG


def test_a_stored_row_nobody_filtered_still_reads_without_its_tags():
    """A backup restored, or a row written by hand: the page of every member shows it."""
    content = f"<p>One &amp; two <em>{'<p>three' * 200}"
    assert content_html(content) == f"<p>One &amp; two {'three' * 200}</p>"


@pytest.mark.asyncio
async def test_every_surface_of_the_editor_answers_a_refusal(client, db_session, admin_user):
    await make_portal_user(db_session, username="alice", role="admin")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    client.cookies.set("mk_token", session_token(admin_user.username, "admin"))
    content = TANGLED["marks left open"]
    article = {"category": "general", "title": "Title"}

    answers = [
        await client.post("/api/portal/news", json={"title": "News", "content": content}),
        await client.post("/api/portal/news/preview", json={"content": content}),
        await client.post("/api/portal/admin/help/articles", json={**article, "body_html": content}),
        await client.patch("/api/portal/admin/settings", json={"donation.message": content}),
        await client.put("/api/portal/admin/gdpr/settings", json={"privacy_text_fr": content}),
    ]

    assert [(answer.status_code, answer.json()) for answer in answers] == (
        [(400, {"detail": CONTENT_UNREADABLE})] * len(answers)
    )
    assert await db_session.get(News, 1) is None
