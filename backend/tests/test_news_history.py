"""What may be read again: the news for the members and for the administrators, a page at a time, and the
results of the polls, without a name."""
from datetime import timedelta

import pytest

from tests._news_helpers import NEWS, add_news, reacted, signed_in
from tests._polls_helpers import NAMED, POLLS, add_poll, answered, ended
from tests._portal_profile_helpers import make_portal_user

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


@pytest.fixture
async def people(db_session) -> None:
    for name, role in (("alice", "viewer"), ("bob", "viewer"), ("mona", "moderator"), ("ada", "admin")):
        await make_portal_user(db_session, username=name, display_name=f"{name.title()} In Town", role=role)


async def _pages(client, name: str, path: str, *, limit: int = 20, **query) -> list[list[dict]]:
    """Every page, in the order « Load more » reads them."""
    pages, cursor = [], None
    while True:
        params = query | {"limit": limit} | ({"cursor": cursor} if cursor else {})
        answer = await signed_in(client, name).get(path, params=params)
        assert answer.status_code == 200, answer.text
        page = answer.json()
        pages.append(page["items"])
        cursor = page["next_cursor"]
        if not cursor or not page["items"]:
            return pages


async def _titles(client, name: str, path: str, **query) -> list[str]:
    return [item["title"] for page in await _pages(client, name, path, **query) for item in page]


async def test_the_history_keeps_what_came_out_over_or_not(client, db_session, people):
    await add_news(db_session, "Over", starts_in=-DAY, ends_in=-HOUR, pinned=True)
    live = await add_news(db_session, "Live")
    await add_news(db_session, "To come", starts_in=HOUR)
    await add_news(db_session, "Cut", reactions_enabled=False)
    await reacted(client, "bob", live, "love")

    [items, *_] = await _pages(client, "alice", f"{NEWS}/history")
    assert [(item["title"], item["live"], item["reactions"]) for item in items] == [
        ("Cut", True, None), ("Live", True, {"counts": {"love": 1}, "mine": None}), ("Over", False, {"counts": {}, "mine": None}),
    ]
    assert items[0].keys() == {"id", "title", "content", "image_url", "type", "pinned", "created_at", "live", "reactions"}


async def test_the_history_comes_a_page_at_a_time_each_news_once(client, db_session, people):
    for number in range(7):
        await add_news(db_session, f"News {number}", pinned=number == 1)
    assert await _titles(client, "alice", f"{NEWS}/history", limit=3) == [f"News {n}" for n in range(6, -1, -1)]
    assert await _titles(client, "alice", f"{NEWS}/history", cursor="nonsense") == [f"News {n}" for n in range(6, -1, -1)]


async def test_the_administration_sorts_what_is_over_apart(client, db_session, people):
    await add_news(db_session, "Over, pinned", ends_in=-DAY, pinned=True)
    await add_news(db_session, "Over", ends_in=-HOUR)
    await add_news(db_session, "Pinned", pinned=True)
    await add_news(db_session, "To come", starts_in=HOUR)
    await add_news(db_session, "Live", ends_in=HOUR)

    assert await _titles(client, "ada", f"{NEWS}/admin", past="false", limit=2) == ["Pinned", "Live", "To come"]
    assert await _titles(client, "ada", f"{NEWS}/admin", past="true", limit=1) == ["Over", "Over, pinned"]
    assert len(await _titles(client, "ada", f"{NEWS}/admin")) == 5
    assert all("stats" in item for page in await _pages(client, "ada", f"{NEWS}/admin", past="true") for item in page)


async def test_the_results_the_members_were_shown_stay_without_a_name(client, db_session, people):
    named = await add_poll(db_session, question="Named?", free_text=True, **NAMED)
    nameless = await add_poll(db_session, question="Nameless?")
    await answered(client, "bob", named, [0, ], key=None)
    await answered(client, "mona", named, [2], text="My secret", key=None)
    await answered(client, "bob", nameless, [1])
    await ended(db_session, named, nameless)
    long_ago = await add_poll(db_session, question="Long ago?", ends_in=-90 * DAY, result_days=1)
    for hidden in ({"result_days": None}, {"results_visible": False}, {"audience": "admins"}, {"ends_in": DAY}):
        await add_poll(db_session, question="Kept from them?", **({"ends_in": -DAY} | hidden))

    for reader in ("alice", "bob", "ada"):
        answer = await signed_in(client, reader).get(f"{POLLS}/history")
        items = {item["id"]: item for item in answer.json()["items"]}
        if reader != "ada":  # one of them asks the administrators alone
            assert set(items) == {named, nameless, long_ago}
        assert (items[named]["votes"], items[named]["voters"], items[named]["shows_names"]) == ([1, 0, 1], 2, False)
        assert (items[nameless]["votes"], items[nameless]["shows_names"]) == ([0, 1], False)
        for kept_from_them in ("In Town", "My secret", '"answer"', '"answered"', "ballots", '"tag"'):
            assert kept_from_them not in answer.text

    # Past the days its result shows, neither the names nor the texts can be asked for.
    assert (await signed_in(client, "alice").get(f"{POLLS}/{long_ago}/answers", params={"pick": 0})).status_code == 404


async def test_the_results_come_a_page_at_a_time_each_once(client, db_session, people):
    polls = [await add_poll(db_session, question=f"Poll {n}?", ends_in=-DAY * (n + 1)) for n in range(5)]
    pages = await _pages(client, "alice", f"{POLLS}/history", limit=2)
    assert [item["id"] for page in pages for item in page] == polls[::-1]


async def test_catching_up_on_the_history_is_not_refused(client, db_session, people):
    news = [await add_news(db_session, f"News {n}") for n in range(40)]
    alice = signed_in(client, "alice")
    assert {(await alice.post(f"{NEWS}/{one}/opened")).status_code for one in news} == {200}
