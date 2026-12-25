"""The home row of the awarded films, and the page it opens."""
import pytest

from services.portal.discover_categories import discover_category
from services.portal.discover_lists import get_oscar_winners
from tests._adult_marks_helpers import serve_lists


@pytest.mark.asyncio
async def test_the_row_chooses_its_films_as_the_page_it_opens(db_session, monkeypatch):
    """It asked for those of a keyword, which was that of Christmas."""
    tmdb = serve_lists(monkeypatch)
    await get_oscar_winners(db_session)
    await discover_category(db_session, "oscars")

    asked = [call.kwargs["params"] for call in tmdb.get.await_args_list]
    chosen = [
        {key: params.get(key) for key in ("sort_by", "vote_count.gte", "vote_average.gte", "with_keywords")} for params in asked
    ]
    assert len(chosen) > 1
    assert all(one == {
        "sort_by": "vote_average.desc", "vote_count.gte": "1500", "vote_average.gte": "7.5", "with_keywords": None,
    } for one in chosen)
