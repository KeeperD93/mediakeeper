"""Several people write to the same list at the same moment: on PostgreSQL, one after the other."""
import asyncio

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_LIST_TITLE_ADDED
from models.portal.event import MKNotification
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    PRIVACY_PRIVATE,
    UserList,
    UserListContributor,
    UserListItem,
)
from services.portal import lists as svc
from services.portal import lists_admin, lists_entry, lists_items
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres

pytestmark = [needs_postgres, pytest.mark.asyncio]


def films(first: int, count: int) -> list[dict]:
    return [{"tmdb_id": n, "media_type": "movie", "title": f"Test Movie {n}"} for n in range(first, first + count)]


@pytest.fixture
async def scene(db_session, monkeypatch, titles_known_to_tmdb):
    async def nothing(*_, **__):
        return []

    monkeypatch.setattr(lists_entry, "MAX_ITEMS_PER_GESTURE", 200)
    monkeypatch.setattr(svc, "_rl_bucket", {})
    monkeypatch.setattr("services.portal.achievements.safe_check_all_achievements", nothing)
    ids = [(await make_portal_user(db_session, username=name))[0].id for name in ("alice", "bob", "carol")]
    shared = UserList(user_id=ids[0], name="Test list", privacy=PRIVACY_COLLABORATIVE)
    db_session.add(shared)
    await db_session.commit()
    return (shared.id, *ids)


async def _at_once(db_session, *acts):
    async def alone(act):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            return await act(db)

    async with asyncio.timeout(60):
        return await asyncio.gather(*map(alone, acts))


async def _count(db_session, column) -> int:
    return await db_session.scalar(select(func.count(column)))


async def test_a_ceiling_holds_against_several_adds_at_once(db_session, scene, monkeypatch):
    shared, alice, bob, carol = scene
    monkeypatch.setattr(lists_entry, "MAX_ITEMS_PER_CONTRIBUTOR", 50)
    monkeypatch.setattr(lists_entry, "MAX_ITEMS_PER_LIST", 130)

    async def add_at_once(first, people):
        await _at_once(db_session, *(
            lambda db, who=who, n=n: lists_items.add_items(db, shared, who, films(1 + 40 * n, 40))
            for n, who in enumerate(people, first)
        ))

    async def held_by(who):
        return await db_session.scalar(select(func.count()).where(UserListItem.added_by_user_id == who))

    await add_at_once(0, (bob, bob, bob))
    assert await held_by(bob) == 50

    # The others share 80 places, the owner has all of them: Carol gets from none to 30, as the turns go.
    await add_at_once(3, (alice, carol, alice, carol, alice, alice))
    assert (await _count(db_session, UserListItem.id), await held_by(bob)) == (130, 50)
    assert await held_by(carol) <= 30


async def test_two_first_adds_make_one_contributor(db_session, scene):
    shared, _, bob, _ = scene
    answers = await _at_once(db_session, *(
        lambda db, n=n: lists_items.add_items(db, shared, bob, films(n, 1)) for n in range(1, 5)
    ))
    assert [one["added"] for one in answers] == [1] * 4
    assert await _count(db_session, UserListContributor.id) == 1


async def test_titles_put_in_at_once_make_one_line_of_the_bell(db_session, scene):
    shared, alice, bob, carol = scene
    await _at_once(db_session, *(
        lambda db, n=n, who=who: lists_items.add_items(db, shared, who, films(n * 10, 2))
        for n, who in enumerate((bob, carol, bob, carol), 1)
    ))
    [line] = await db_session.scalars(select(MKNotification).where(MKNotification.user_id == alice))
    assert (line.type, line.payload["count"]) == (NOTIF_LIST_TITLE_ADDED, 8)


async def test_the_same_titles_in_another_order_wait_for_each_other(db_session, scene):
    shared, _, bob, carol = scene
    answers = await _at_once(
        db_session,
        lambda db: lists_items.add_items(db, shared, bob, films(1, 100)),
        lambda db: lists_items.add_items(db, shared, carol, films(1, 100)[::-1]),
    )
    assert sorted(one["added"] for one in answers) == [0, 100]


async def test_moves_that_cross_do_not_block_each_other(db_session, scene):
    shared, alice, _, _ = scene
    other = UserList(user_id=alice, name="Other", privacy=PRIVACY_PRIVATE)
    db_session.add(other)
    await db_session.flush()
    here = [UserListItem(list_id=shared, added_by_user_id=alice, tmdb_id=n, media_type="movie") for n in range(1, 40)]
    there = [UserListItem(list_id=other.id, added_by_user_id=alice, tmdb_id=n, media_type="movie") for n in range(50, 90)]
    db_session.add_all(here + there)
    await db_session.commit()
    answers = await _at_once(
        db_session,
        lambda db: lists_items.move_items(db, shared, other.id, alice, [one.id for one in here]),
        lambda db: lists_items.move_items(db, other.id, shared, alice, [one.id for one in there]),
    )
    assert [one["added"] for one in answers] == [39, 40]


async def test_an_administrator_shuts_somebody_out_while_they_write(db_session, scene):
    """The last title of Bob goes as he is silenced: no error, and no way back in by adding."""
    shared, alice, bob, _ = scene
    for n in range(1, 9):
        await _at_once(db_session, lambda db, n=n: lists_items.add_items(db, shared, bob, films(n, 1)))
        await _at_once(
            db_session,
            lambda db, n=n: lists_items.remove_items(db, shared, bob, items=films(n, 1)),
            lambda db: lists_admin.admin_mute_contributor(db, shared, bob, alice, True),
        )
        row = await db_session.scalar(
            select(UserListContributor).where(UserListContributor.user_id == bob).execution_options(populate_existing=True)
        )
        left = await db_session.scalar(select(func.count(UserListItem.id)))
        await db_session.commit()
        # Silenced first, he is refused and stays out; gone first, there was nobody to silence.
        assert (row.muted, left) == (True, 1) if row else left == 0
        if row:
            return


async def test_nothing_enters_a_list_once_it_is_private(db_session, scene, monkeypatch):
    """The owner closes it while an add is under way: the add is before, or refused."""
    shared, alice, bob, _ = scene
    checked = asyncio.Event()
    real = lists_entry._room

    async def slowly(*args):
        checked.set()
        await asyncio.sleep(0.3)
        return await real(*args)

    monkeypatch.setattr(lists_entry, "_room", slowly)
    closed_with = []

    async def close(db):
        await checked.wait()
        await svc.update_list(db, shared, alice, {"privacy": PRIVACY_PRIVATE})
        closed_with.append(await db.scalar(select(func.count(UserListItem.id))))

    await _at_once(db_session, lambda db: lists_items.add_items(db, shared, bob, films(1, 5)), close)
    late = await _at_once(db_session, lambda db: lists_items.add_items(db, shared, bob, films(10, 1)))

    assert (closed_with, late) == ([5], [{"error": "forbidden"}])
    assert await _count(db_session, UserListItem.id) == 5
