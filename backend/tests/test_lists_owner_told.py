"""The owner of a shared list is told of the titles others put in: one line of the bell until it is read."""
import pytest
from sqlalchemy import select

from constants.notifications import NOTIF_LIST_TITLE_ADDED
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from models.portal.social import PRIVACY_COLLABORATIVE, PRIVACY_PRIVATE, UserListItem
from services.portal import lists_news
from tests import test_lists_collaborative as bench

pytestmark = pytest.mark.asyncio
fresh_pace, people, shared = bench.fresh_pace, bench.people, bench.shared


@pytest.fixture
def bell(db_session):
    """What the bell of somebody holds about lists: (list, titles, read), the last told first."""
    async def lines(user_id: int) -> list[tuple[str, int, bool]]:
        rows = await db_session.scalars(select(MKNotification).where(
            MKNotification.user_id == user_id, MKNotification.type == NOTIF_LIST_TITLE_ADDED,
        ).order_by(MKNotification.id.desc()).execution_options(populate_existing=True))
        return [(one.payload["title"], one.payload["count"], one.read) for one in rows]
    return lines


@pytest.fixture
async def alice(people, shared, db_session) -> int:
    page = (await people.ask("alice", "GET", f"/{shared}")).json()
    return page["owner_id"]


async def _read_all(db_session, user_id: int) -> None:
    for one in await db_session.scalars(select(MKNotification).where(MKNotification.user_id == user_id)):
        one.read = True
    await db_session.commit()


async def test_what_comes_in_makes_one_line_until_it_is_read(people, shared, alice, bell, db_session):
    await people.add("bob", shared, 1)
    assert await bell(alice) == [("Test list", 1, False)]
    await people.add("carol", shared, 2, 3)
    assert await bell(alice) == [("Test list", 3, False)]

    await _read_all(db_session, alice)
    await people.add("bob", shared, 4)
    assert await bell(alice) == [("Test list", 1, False), ("Test list", 3, True)]


async def test_a_title_taken_back_is_no_longer_counted(people, shared, alice, bell):
    await people.add("bob", shared, 1, 2)
    await people.ask("bob", "DELETE", f"/{shared}/items", items=[bench.film(1)])
    assert await bell(alice) == [("Test list", 1, False)]
    await people.ask("bob", "DELETE", f"/{shared}/contributors/me")
    assert await bell(alice) == []


async def test_neither_their_own_titles_nor_a_choice_against_it_tell_the_owner(people, shared, alice, bell, db_session):
    await people.add("alice", shared, 1)
    assert await bell(alice) == []

    db_session.add(UserNotificationSettings(user_id=alice, situations={NOTIF_LIST_TITLE_ADDED: False}))
    await db_session.commit()
    assert (await people.add("bob", shared, 2)).status_code == 200
    assert await bell(alice) == []


async def test_each_list_has_its_line_and_a_copy_counts_all_its_titles(people, shared, alice, bell, db_session):
    other = (await people.ask("alice", "POST", name="Other list", privacy=PRIVACY_COLLABORATIVE)).json()["id"]
    own = (await people.ask("bob", "POST", name="Own", privacy=PRIVACY_PRIVATE)).json()["id"]
    await people.add("bob", own, 1, 2, 3)
    ids = list(await db_session.scalars(select(UserListItem.id).where(UserListItem.list_id == own)))

    await people.ask("bob", "POST", f"/{own}/copy-items", dst_list_id=shared, item_ids=ids)
    await people.ask("bob", "POST", f"/{own}/move", dst_list_id=other, item_ids=ids[:1])

    assert await bell(alice) == [("Other list", 1, False), ("Test list", 3, False)]


async def test_the_line_never_says_who(people, shared, alice, db_session):
    erin = await people.join("erin", is_public=False)
    await people.add("erin", shared, 1)

    [line] = await db_session.scalars(select(MKNotification).where(MKNotification.user_id == alice))
    assert set(line.payload) == {"list_id", "title", "first", "count"}
    assert erin not in (line.payload["list_id"], line.payload["count"])


async def test_a_title_enters_even_when_the_owner_cannot_be_told(people, shared, alice, bell, monkeypatch):
    async def broken(*_, **__):
        raise RuntimeError("test")

    monkeypatch.setattr(lists_news.notif_svc, "create", broken)
    assert (await people.add("bob", shared, 1)).json()["added"] == 1
    assert set(await people.titles("bob", shared)) == {1}
    assert await bell(alice) == []
