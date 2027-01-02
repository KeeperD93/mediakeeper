"""The pages of the news in the administration: each item once, the pinned ones first."""
import pytest

from tests._news_helpers import NEWS, add_news, signed_in
from tests._portal_profile_helpers import make_portal_user


@pytest.mark.parametrize("pinned", [(), (0,), (0, 3), (0, 1, 2, 3, 4, 5, 6)])
@pytest.mark.parametrize("limit", [1, 2, 3, 20])
async def test_each_news_comes_once_wherever_a_page_ends(client, db_session, pinned, limit):
    await make_portal_user(db_session, username="ada", role="admin")
    for number in range(7):
        await add_news(db_session, f"News {number}", pinned=number in pinned)
    ada, read, cursor = signed_in(client, "ada"), [], None
    for _ in range(9):
        page = (await ada.get(f"{NEWS}/admin", params={"limit": limit} | ({"cursor": cursor} if cursor else {}))).json()
        read += [item["title"] for item in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    first = sorted(pinned, reverse=True)
    rest = [number for number in range(6, -1, -1) if number not in pinned]
    assert read == [f"News {number}" for number in [*first, *rest]]
