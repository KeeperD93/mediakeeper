"""The address of a news image: only a host the portal can actually display.

The rule lives in the service (``services.portal.news``) rather than in the
Pydantic schema, so a refusal comes back as a 400 carrying its own code and
the admin form can word it. The schema keeps the length bound.
"""
import pytest

from api.portal.news import CreateNews
from constants.portal_content import INVALID_IMAGE_URL
from services.portal.news import NewsInputError, _clean_image_url


@pytest.mark.parametrize("raw", [
    "https://image.tmdb.org/t/p/w500/test.jpg",
    " https://i.imgur.com/test.png ",
])
def test_an_address_on_an_allowed_host_is_kept(raw):
    assert _clean_image_url(raw) == raw.strip()


@pytest.mark.parametrize("raw", [
    "https://example.test/news.png",          # host outside the whitelist
    "http://image.tmdb.org/t/p/w500/x.jpg",   # http, not https
    "https://image.tmdb.org@example.test/x",  # userinfo bypass
    "javascript:alert(1)",
    "/api/emby/image/1",
])
def test_an_address_the_portal_cannot_show_is_refused(raw):
    with pytest.raises(NewsInputError) as excinfo:
        _clean_image_url(raw)

    assert excinfo.value.code == INVALID_IMAGE_URL


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_an_empty_field_clears_the_image(raw):
    assert _clean_image_url(raw) is None


def test_the_schema_still_bounds_the_length():
    with pytest.raises(ValueError):
        CreateNews(title="News", content="Content", image_url="https://i.imgur.com/" + "a" * 500)
