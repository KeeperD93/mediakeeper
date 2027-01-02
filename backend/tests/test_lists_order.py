"""The order of a player's lists is the query's, never whatever the database hands back.

SQLite returns equal rows in insertion order anyway: only the query itself can show that
the tie is settled, which PostgreSQL does not do on its own once a row has been updated.
"""
import pytest
from sqlalchemy import event, select

from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    PRIVACY_PRIVATE,
    UserList,
    UserListContributor,
    UserListItem,
)
from services.portal.lists_items import copy_items
from services.portal.lists_query import get_user_lists
from tests._portal_profile_helpers import make_portal_user
from tests._session_tokens import session_token


async def _lists_and_statements(db, user_id: int) -> tuple[list[str], list[str]]:
    statements: list[str] = []

    def capture(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(" ".join(statement.split()))

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", capture)
    try:
        lists = await get_user_lists(db, user_id)
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    return [row["name"] for row in lists], statements


@pytest.mark.asyncio
async def test_lists_of_the_same_rank_have_a_settled_order(db_session):
    alice, _ = await make_portal_user(db_session, username="alice")
    bob, _ = await make_portal_user(db_session, username="bob")
    db_session.add_all(
        UserList(user_id=alice.id, name=f"Mine {n}", privacy=PRIVACY_PRIVATE) for n in range(3)
    )
    shared = UserList(user_id=bob.id, name="Shared", privacy=PRIVACY_COLLABORATIVE)
    db_session.add(shared)
    await db_session.flush()
    db_session.add(UserListContributor(list_id=shared.id, user_id=alice.id))
    await db_session.commit()

    names, statements = await _lists_and_statements(db_session, alice.id)

    assert names == ["Mine 0", "Mine 1", "Mine 2", "Shared"]
    assert any(s.endswith("ORDER BY user_lists.sort_order, user_lists.id") for s in statements)
    assert any(s.endswith("ORDER BY user_lists.updated_at DESC, user_lists.id DESC") for s in statements)


@pytest.mark.asyncio
async def test_a_copy_keeps_the_order_of_the_titles(client, db_session):
    """The one they were added in, and not that of their numbers."""
    (alice, _), numbers = await make_portal_user(db_session, username="alice"), [300, 100, 400, 200]
    client.cookies.set("rq_token", session_token("alice", "portal"))
    lists = [(await client.post("/api/portal/lists", json={"name": name})).json()["id"] for name in ("Top", "Some")]
    for number in numbers:
        await client.post(f"/api/portal/lists/{lists[0]}/items", json={"items": [{"tmdb_id": number, "media_type": "movie"}]})

    async def titles(list_id: int) -> dict[int, int]:
        rows = await db_session.execute(select(UserListItem.id, UserListItem.tmdb_id).where(UserListItem.list_id == list_id))
        return dict(sorted(tuple(row) for row in rows))

    whole = (await client.post(f"/api/portal/lists/{lists[0]}/copy", json={})).json()["id"]
    await copy_items(db_session, lists[0], lists[1], alice.id, list(await titles(lists[0])))
    assert [list((await titles(list_id)).values()) for list_id in (whole, lists[1])] == [numbers] * 2
