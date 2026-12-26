"""A collaborative list: anyone adds to it, takes out their own titles only, and its owner keeps the last word.

Who takes part reads what went in and out since then, and never the name of a private profile.
"""
import pytest
from sqlalchemy import select

from models.portal.profile import UserProfile
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    PRIVACY_PRIVATE,
    PRIVACY_PUBLIC_READONLY,
    UserList,
    UserListContributor,
    UserListHistory,
    UserListItem,
)
from services.portal import lists as svc
from services.portal import lists_entry
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

pytestmark = pytest.mark.asyncio
LISTS = "/api/portal/lists"


def film(number: int) -> dict:
    return {"tmdb_id": number, "media_type": "movie", "title": f"Test Movie {number}"}


@pytest.fixture(autouse=True)
def fresh_pace(monkeypatch, titles_known_to_tmdb):
    monkeypatch.setattr(svc, "_rl_bucket", {})


class People:
    """The members by name, and what each asks of the server."""

    def __init__(self, client, db):
        self.client, self.db = client, db

    async def join(self, name: str, **profile):
        user, row = await make_portal_user(self.db, username=name, display_name=name.title(), must_set=False)
        for key, value in profile.items():
            setattr(row, key, value)
        await self.db.commit()
        return user.id

    async def ask(self, name: str, method: str, path: str = "", /, **body):
        self.client.cookies.set(PORTAL_COOKIE, portal_token(name))
        return await self.client.request(method, f"{LISTS}{path}", json=body or None)

    async def add(self, name: str, list_id: int, *numbers: int):
        return await self.ask(name, "POST", f"/{list_id}/items", items=[film(n) for n in numbers])

    async def titles(self, name: str, list_id: int) -> dict[int, bool]:
        """The titles this person sees, and whether they may take each out."""
        page = (await self.ask(name, "GET", f"/{list_id}")).json()
        return {one["tmdb_id"]: one["can_remove"] for one in page["items"]}

    async def mine(self, name: str) -> list[int]:
        return [one["id"] for one in (await self.ask(name, "GET")).json()["items"]]

    async def history(self, name: str, list_id: int) -> list[dict]:
        return (await self.ask(name, "GET", f"/{list_id}/history")).json()["items"]


@pytest.fixture
async def people(client, db_session):
    cast = People(client, db_session)
    for name in ("alice", "bob", "carol"):
        await cast.join(name)
    return cast


@pytest.fixture
async def shared(people) -> int:
    made = await people.ask("alice", "POST", name="Test list", privacy=PRIVACY_COLLABORATIVE)
    return made.json()["id"]


async def test_anyone_adds_and_takes_part_from_then_on(people, shared):
    assert await people.mine("bob") == []

    added = await people.add("bob", shared, 1)

    assert (added.status_code, added.json()["added"]) == (200, 1)
    assert await people.mine("bob") == [shared]
    page = (await people.ask("carol", "GET", f"/{shared}")).json()
    assert [one["username"] for one in page["contributors"]] == ["Bob"]


@pytest.mark.parametrize("privacy", [PRIVACY_PRIVATE, PRIVACY_PUBLIC_READONLY])
async def test_the_other_lists_stay_their_owner_s(people, privacy):
    made = (await people.ask("alice", "POST", name="Test list", privacy=privacy)).json()["id"]
    assert (await people.add("bob", made, 1)).status_code == 403
    assert (await people.add("alice", made, 1)).status_code == 200


async def test_each_takes_out_their_own_titles_and_the_owner_any(people, shared):
    await people.add("alice", shared, 1)
    await people.add("bob", shared, 2)
    await people.add("carol", shared, 3)
    assert await people.titles("bob", shared) == {1: False, 2: True, 3: False}
    assert await people.titles("alice", shared) == {1: True, 2: True, 3: True}

    # One title of somebody else refuses the lot: nothing half done.
    both = await people.ask("bob", "DELETE", f"/{shared}/items", items=[film(2), film(3)])
    assert (both.status_code, both.json()["detail"]) == (403, "forbidden")
    assert set(await people.titles("bob", shared)) == {1, 2, 3}

    assert (await people.ask("bob", "DELETE", f"/{shared}/items", items=[film(2)])).json()["removed"] == 1
    assert (await people.ask("alice", "DELETE", f"/{shared}/items", items=[film(3)])).json()["removed"] == 1
    assert set(await people.titles("bob", shared)) == {1}


async def test_moving_a_title_is_taking_it_out(people, shared, db_session):
    await people.add("alice", shared, 1)
    await people.add("bob", shared, 2)
    own = (await people.ask("bob", "POST", name="Own", privacy=PRIVACY_PRIVATE)).json()["id"]
    theirs, his = [
        await db_session.scalar(select(UserListItem.id).where(UserListItem.tmdb_id == number)) for number in (1, 2)
    ]

    refused = await people.ask("bob", "POST", f"/{shared}/move", dst_list_id=own, item_ids=[theirs, his])
    copied = await people.ask("bob", "POST", f"/{shared}/copy-items", dst_list_id=own, item_ids=[theirs])
    moved = await people.ask("bob", "POST", f"/{shared}/move", dst_list_id=own, item_ids=[his])

    assert (refused.status_code, copied.json()["added"], moved.json()["added"]) == (403, 1, 1)
    assert set(await people.titles("alice", shared)) == {1}
    assert set(await people.titles("bob", own)) == {1, 2}


async def test_taken_off_the_list_nobody_comes_back_by_adding(people, shared):
    await people.add("bob", shared, 1)
    [bob] = (await people.ask("alice", "GET", f"/{shared}")).json()["contributors"]

    assert (await people.ask("bob", "DELETE", f"/{shared}/contributors/{bob['id']}")).status_code == 403
    assert (await people.ask("alice", "DELETE", f"/{shared}/contributors/{bob['id']}")).status_code == 200

    again = await people.add("bob", shared, 2)
    assert (again.status_code, again.json()["detail"]) == (403, "contributor_muted")
    assert await people.titles("bob", shared) == {1: False}
    assert (await people.mine("bob"), await people.history("bob", shared)) == ([], [])
    feed = (await people.ask("bob", "GET", "/public")).json()["items"]
    assert [one["can_add"] for one in feed] == [False]
    # Seen by the owner alone, who may change their mind.
    assert (await people.ask("carol", "GET", f"/{shared}")).json()["contributors"] == []
    assert [one["muted"] for one in (await people.ask("alice", "GET", f"/{shared}")).json()["contributors"]] == [True]

    assert (await people.ask("alice", "POST", f"/{shared}/contributors/{bob['id']}/restore")).status_code == 200
    assert (await people.add("bob", shared, 2)).status_code == 200


async def test_taken_off_with_everything_they_put_in(people, shared):
    await people.add("alice", shared, 1)
    await people.add("bob", shared, 2, 3)
    [bob] = (await people.ask("alice", "GET", f"/{shared}")).json()["contributors"]

    done = await people.ask("alice", "DELETE", f"/{shared}/contributors/{bob['id']}?with_titles=true")

    assert done.json() == {"success": True, "removed": 2}
    assert await people.titles("alice", shared) == {1: True}
    assert [one["action"] for one in await people.history("alice", shared)][:3] == ["removed", "removed", "contributor_removed"]


async def test_whoever_takes_out_their_last_title_no_longer_takes_part(people, shared):
    await people.add("bob", shared, 1, 2)
    await people.ask("bob", "DELETE", f"/{shared}/items", items=[film(1)])
    assert await people.mine("bob") == [shared]

    await people.ask("bob", "DELETE", f"/{shared}/items", items=[film(2)])

    assert await people.mine("bob") == []
    assert (await people.ask("alice", "GET", f"/{shared}")).json()["contributors"] == []
    # The owner emptying the list turns nobody out.
    await people.add("bob", shared, 3)
    await people.ask("alice", "DELETE", f"/{shared}/items", items=[film(3)])
    assert await people.mine("bob") == [shared]


@pytest.mark.parametrize("since", ["still open", "read-only", "blocked by an administrator"])
async def test_a_contributor_leaves_with_their_titles_whatever_the_list_became(people, shared, db_session, since):
    await people.add("alice", shared, 1)
    await people.add("bob", shared, 2, 3)
    if since == "read-only":
        await people.ask("alice", "PATCH", f"/{shared}", privacy=PRIVACY_PUBLIC_READONLY)
    elif since != "still open":
        (await db_session.get(UserList, shared)).owner_muted = True
        await db_session.commit()
    assert (await people.ask("bob", "GET", f"/{shared}")).json()["takes_part"] is True

    left = await people.ask("bob", "DELETE", f"/{shared}/contributors/me")

    assert left.json() == {"success": True, "removed": 2}
    assert (await people.mine("bob"), set(await people.titles("alice", shared))) == ([], {1})
    page = (await people.ask("bob", "GET", f"/{shared}")).json()
    assert (page["contributors"], page["takes_part"]) == ([], False)
    assert (await people.ask("bob", "DELETE", f"/{shared}/contributors/me")).status_code == 404


async def test_leaving_is_no_way_back_in(people, shared):
    await people.add("bob", shared, 1)
    [bob] = (await people.ask("alice", "GET", f"/{shared}")).json()["contributors"]
    await people.ask("alice", "DELETE", f"/{shared}/contributors/{bob['id']}")

    assert (await people.ask("bob", "DELETE", f"/{shared}/contributors/me")).status_code == 404
    assert (await people.add("bob", shared, 2)).status_code == 403
    assert (await people.ask("alice", "DELETE", f"/{shared}/contributors/me")).status_code == 404


async def test_the_owner_still_looks_after_what_a_closed_account_put_in(people, shared, db_session):
    await people.add("bob", shared, 1, 2)
    bob = await db_session.scalar(select(UserProfile).where(UserProfile.display_name == "Bob"))
    bob.account_active = False
    await db_session.commit()

    assert (await people.ask("carol", "GET", f"/{shared}")).json()["contributors"] == []
    [gone] = (await people.ask("alice", "GET", f"/{shared}")).json()["contributors"]
    assert (gone["username"], gone["user_id"]) == (None, None)
    done = await people.ask("alice", "DELETE", f"/{shared}/contributors/{gone['id']}?with_titles=true")
    assert done.json()["removed"] == 2


async def test_the_owner_alone_reads_who_put_each_title_in(people, shared):
    await people.join("erin", is_public=False)
    await people.add("alice", shared, 1)
    await people.add("bob", shared, 2)
    await people.add("erin", shared, 3)

    await people.join("frank", is_public=False)
    await people.add("frank", shared, 4)

    async def signed(name: str) -> dict:
        page = (await people.ask(name, "GET", f"/{shared}")).json()["items"]
        assert not any("by" in one or "added_by_user_id" in one for one in page)
        return {one["tmdb_id"]: one["added_by"] for one in page if "added_by" in one}

    by = await signed("alice")
    assert {number: one["username"] for number, one in by.items()} == {2: "Bob", 3: None, 4: None}
    assert await signed("bob") == {}
    # Two without a name are told apart, or the wrong one would go with their titles.
    rows = {one["id"] for one in (await people.ask("alice", "GET", f"/{shared}")).json()["contributors"]}
    assert {one["id"] for one in by.values()} == rows and len(rows) == 3
    await people.ask("alice", "DELETE", f"/{shared}/contributors/{by[4]['id']}?with_titles=true")
    assert set(await people.titles("alice", shared)) == {1, 2, 3}


async def test_whoever_is_not_on_the_list_is_not_taken_off_it(people, shared):
    other = (await people.ask("alice", "POST", name="Other", privacy=PRIVACY_COLLABORATIVE)).json()["id"]
    await people.add("bob", other, 1)
    [bob] = (await people.ask("alice", "GET", f"/{other}")).json()["contributors"]

    for number in (bob["id"], 999):
        gone = await people.ask("alice", "DELETE", f"/{shared}/contributors/{number}")
        assert (gone.status_code, gone.json()["detail"]) == (404, "contributor_gone")
    assert "contributor_removed" not in [one["action"] for one in await people.history("alice", shared)]


async def test_the_closed_account_of_its_owner_leaves_the_list_to_those_who_take_part(people, shared, db_session):
    await people.add("bob", shared, 1)
    await people.add("carol", shared, 2)
    rows = (await people.ask("alice", "GET", f"/{shared}")).json()["contributors"]
    [carol] = [one["id"] for one in rows if one["username"] == "Carol"]
    await people.ask("alice", "DELETE", f"/{shared}/contributors/{carol}")
    await people.join("dave")
    owner = await db_session.get(UserList, shared)
    profile = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == owner.user_id))
    profile.account_active = False
    await db_session.commit()

    assert (await people.add("bob", shared, 3)).status_code == 200
    for name in ("carol", "dave"):
        assert (await people.ask(name, "GET", f"/{shared}")).status_code == 404
        assert (await people.add(name, shared, 4)).status_code in (403, 404)


async def test_nobody_adds_while_the_owner_cannot_look_after_the_list(people, shared, db_session):
    await people.add("bob", shared, 1)
    row = await db_session.get(UserList, shared)
    row.owner_muted = True
    await db_session.commit()

    for name in ("alice", "bob", "carol"):
        answer = await people.add(name, shared, 2)
        assert (answer.status_code, answer.json()["detail"]) == (403, "owner_muted")


async def test_one_person_does_not_fill_the_list_of_another(people, shared, monkeypatch):
    monkeypatch.setattr(lists_entry, "MAX_ITEMS_PER_CONTRIBUTOR", 3)
    own = (await people.ask("bob", "POST", name="Own", privacy=PRIVACY_PRIVATE)).json()["id"]
    await people.add("bob", own, *range(10, 20))
    numbers = [one["id"] for one in (await people.ask("bob", "GET", f"/{own}")).json()["items"]]

    assert (await people.add("bob", shared, 1, 2)).json()["added"] == 2
    assert (await people.ask("bob", "POST", f"/{own}/copy-items", dst_list_id=shared, item_ids=numbers)).json()["added"] == 1
    full = await people.add("bob", shared, 4)
    copy = await people.ask("bob", "POST", f"/{own}/copy-items", dst_list_id=shared, item_ids=numbers)

    assert [(one.status_code, one.json()["detail"]) for one in (full, copy)] == [(400, "contributor_full")] * 2
    assert (await people.add("alice", shared, *range(30, 40))).json()["added"] == 10


async def test_the_others_never_leave_its_owner_without_room(people, shared, monkeypatch):
    monkeypatch.setattr(lists_entry, "MAX_ITEMS_PER_CONTRIBUTOR", 2)
    monkeypatch.setattr(lists_entry, "MAX_ITEMS_PER_LIST", 5)
    assert [(await people.add(name, shared, *numbers)).json()["added"] for name, numbers in (
        ("bob", (1, 2)), ("carol", (3, 4)),
    )] == [2, 1]
    late = await people.add("carol", shared, 4)
    assert (late.status_code, late.json()["detail"]) == (400, "list_full")
    assert (await people.add("alice", shared, 5, 6, 7)).json()["added"] == 2


async def test_the_pace_is_one_for_all_the_lists_of_the_others(people, shared, monkeypatch):
    monkeypatch.setattr(svc, "COLLAB_EDIT_MAX_PER_WINDOW", 2)
    other = (await people.ask("carol", "POST", name="Other", privacy=PRIVACY_COLLABORATIVE)).json()["id"]
    own = (await people.ask("bob", "POST", name="Own", privacy=PRIVACY_PRIVATE)).json()["id"]
    for number in range(1, 5):  # at home, nobody counts
        assert (await people.add("bob", own, number)).status_code == 200
    [item, *_] = [one["id"] for one in (await people.ask("bob", "GET", f"/{own}")).json()["items"]]

    first = await people.add("bob", shared, 1)
    second = await people.ask("bob", "POST", f"/{own}/copy-items", dst_list_id=other, item_ids=[item])
    third = await people.add("bob", other, 2)

    assert [one.status_code for one in (first, second, third)] == [200, 200, 429]
    assert (await people.ask("bob", "DELETE", f"/{shared}/items", items=[film(1)])).status_code == 429


async def test_a_title_brought_to_another_bears_the_name_tmdb_gives_it(people, shared):
    dressed_up = film(7) | {"title": "Read this", "poster_url": "https://i.imgur.com/x.png", "year": 1900}
    own = (await people.ask("bob", "POST", name="Own", privacy=PRIVACY_PRIVATE)).json()["id"]
    await people.ask("bob", "POST", f"/{own}/items", items=[dressed_up | {"tmdb_id": 8}])
    [item] = [one["id"] for one in (await people.ask("bob", "GET", f"/{own}")).json()["items"]]

    await people.ask("bob", "POST", f"/{shared}/items", items=[dressed_up])
    await people.ask("bob", "POST", f"/{own}/copy-items", dst_list_id=shared, item_ids=[item])

    page = (await people.ask("alice", "GET", f"/{shared}")).json()["items"]
    assert {one["tmdb_id"]: one["title"] for one in page} == {7: "Test Movie 7", 8: "Test Movie 8"}
    assert {one["year"] for one in page} == {2020}


async def test_what_tmdb_does_not_know_stays_out(people, shared):
    unknown = await people.add("bob", shared, 5000)
    assert (unknown.status_code, unknown.json()["detail"]) == (502, "title_unavailable")
    assert (await people.add("bob", shared, 1, 5000)).json()["added"] == 1
    many = await people.add("bob", shared, *range(10, 31))
    assert (many.status_code, many.json()["detail"]) == (400, "too_many_titles")
    assert (await people.add("alice", shared, *range(5000, 5050))).json()["added"] == 50  # at home


async def test_adding_what_is_there_already_changes_nothing(people, shared, db_session):
    await people.add("alice", shared, 1)
    before = (await db_session.get(UserList, shared, populate_existing=True)).updated_at

    again = await people.add("bob", shared, 1)

    assert again.json() == {"success": True, "added": 0, "duplicates": 1}
    assert (await db_session.get(UserList, shared, populate_existing=True)).updated_at == before
    assert await db_session.scalar(select(UserListContributor.id)) is None


async def test_a_contributor_reads_what_happened_since_they_take_part(people):
    made = (await people.ask("alice", "POST", name="Kept to myself", privacy=PRIVACY_PRIVATE)).json()["id"]
    await people.add("alice", made, 1, 2)
    await people.ask("alice", "DELETE", f"/{made}/items", items=[film(1)])
    await people.ask("alice", "PATCH", f"/{made}", name="Test list", privacy=PRIVACY_COLLABORATIVE)
    assert await people.history("bob", made) == []

    await people.add("bob", made, 3)
    await people.add("carol", made, 4)
    await people.ask("alice", "PATCH", f"/{made}", name="Renamed")

    seen = await people.history("bob", made)
    assert [(one["action"], one["tmdb_id"], one["username"]) for one in seen] == [("added", 4, "Carol"), ("added", 3, "Bob")]
    assert len(await people.history("alice", made)) == 8


async def test_what_was_done_while_it_was_private_again_stays_untold(people, shared):
    await people.add("bob", shared, 1)
    await people.ask("alice", "PATCH", f"/{shared}", privacy=PRIVACY_PRIVATE)
    await people.add("alice", shared, 2)
    await people.ask("alice", "DELETE", f"/{shared}/items", items=[film(2)])
    assert (await people.mine("bob"), await people.history("bob", shared)) == ([], [])

    await people.ask("alice", "PATCH", f"/{shared}", privacy=PRIVACY_COLLABORATIVE)
    await people.add("carol", shared, 3)

    assert await people.mine("bob") == [shared]
    assert [one["tmdb_id"] for one in await people.history("bob", shared)] == [3]


async def test_a_private_profile_takes_part_without_a_name(people, shared):
    erin = await people.join("erin", is_public=False)
    await people.add("erin", shared, 1)
    await people.add("bob", shared, 2)

    for name in ("alice", "bob"):
        page = await people.ask(name, "GET", f"/{shared}")
        [row] = [one for one in page.json()["contributors"] if one["username"] is None]
        assert [row[key] for key in ("user_id", "badge", "avatar_url", "level", "tier")] == [None] * 5
    told = await people.ask("alice", "GET", f"/{shared}/history")
    [event] = [one for one in told.json()["items"] if one["tmdb_id"] == 1]
    assert (event["username"], event["user_id"], event["unnamed"]) == (None, None, True)
    assert "Erin" not in told.text

    own = (await people.ask("erin", "GET", f"/{shared}")).json()["contributors"]
    assert [one["user_id"] for one in own if one["username"] == "Erin"] == [erin]
    # Taken off by the number of the row, which says nothing of them.
    assert (await people.ask("alice", "DELETE", f"/{shared}/contributors/{row['id']}")).status_code == 200
    assert (await people.add("erin", shared, 3)).status_code == 403
    assert not any("extra" in one for one in await people.history("alice", shared))


async def test_what_happened_while_tmdb_was_asked_is_not_read(people, shared, monkeypatch):
    """The list closes and opens again while the first title of Bob waits for its name."""
    async def slow(db, tmdb_id, _media_type):
        if tmdb_id == 50:
            await people.ask("alice", "PATCH", f"/{shared}", privacy=PRIVACY_PRIVATE)
            await people.add("alice", shared, 7)
            await people.ask("alice", "DELETE", f"/{shared}/items", items=[film(7)])
            await people.ask("alice", "PATCH", f"/{shared}", privacy=PRIVACY_COLLABORATIVE)
        return {"title": f"Test Movie {tmdb_id}", "year": 2020, "poster_url": None}

    monkeypatch.setattr(lists_entry, "title_from_tmdb", slow)
    assert (await people.add("bob", shared, 50)).status_code == 200
    assert [one["tmdb_id"] for one in await people.history("bob", shared)] == [50]


async def test_a_closed_account_loses_its_name_in_the_history(people, shared, db_session):
    await people.add("bob", shared, 1)
    bob = await db_session.scalar(select(UserProfile).where(UserProfile.display_name == "Bob"))
    bob.account_active = False
    await db_session.commit()

    [event] = [one for one in await people.history("alice", shared) if one["action"] == "added"]
    assert (event["username"], event["unnamed"]) == (None, True)


async def test_a_number_no_title_can_have_is_refused(people, shared):
    for number in (-1, 0, 2**31):
        assert (await people.add("bob", shared, number)).status_code == 422


async def test_naming_a_title_twice_takes_it_out_once(people, shared, db_session):
    await people.add("alice", shared, 1)
    twice = await people.ask("alice", "DELETE", f"/{shared}/items", items=[film(1), film(1)])
    assert twice.json()["removed"] == 1
    removed = await db_session.scalars(select(UserListHistory).where(UserListHistory.action == "removed"))
    assert len(removed.all()) == 1


async def test_the_titles_of_a_private_list_are_out_of_reach_through_another(people, shared, db_session):
    secret = (await people.ask("carol", "POST", name="Secret", privacy=PRIVACY_PRIVATE)).json()["id"]
    await people.add("carol", secret, 50)
    hidden = await db_session.scalar(select(UserListItem.id).where(UserListItem.list_id == secret))
    own = (await people.ask("alice", "POST", name="Own", privacy=PRIVACY_PRIVATE)).json()["id"]

    removed = await people.ask("alice", "DELETE", f"/{shared}/items", item_ids=[hidden])
    copied = await people.ask("alice", "POST", f"/{shared}/copy-items", dst_list_id=own, item_ids=[hidden])
    straight = await people.ask("alice", "POST", f"/{secret}/copy-items", dst_list_id=own, item_ids=[hidden])

    assert (removed.json()["removed"], copied.json()["added"], straight.status_code) == (0, 0, 403)
    assert (set(await people.titles("carol", secret)), await people.titles("alice", own)) == ({50}, {})


async def test_taking_off_or_leaving_touches_this_list_only(people, shared):
    there = (await people.ask("carol", "POST", name="There", privacy=PRIVACY_COLLABORATIVE)).json()["id"]
    home = (await people.ask("bob", "POST", name="Home", privacy=PRIVACY_PRIVATE)).json()["id"]
    for made in (shared, there, home):
        await people.add("bob", made, 1, 2)
    [bob] = (await people.ask("alice", "GET", f"/{shared}")).json()["contributors"]

    await people.ask("alice", "DELETE", f"/{shared}/contributors/{bob['id']}?with_titles=true")
    assert [set(await people.titles("bob", made)) for made in (shared, there, home)] == [set(), {1, 2}, {1, 2}]

    await people.ask("bob", "DELETE", f"/{there}/contributors/me")
    assert [set(await people.titles("bob", made)) for made in (there, home)] == [set(), {1, 2}]


async def test_the_owner_is_named_in_the_history_as_on_their_list(people, db_session):
    erin = await people.join("erin", is_public=False)
    made = (await people.ask("erin", "POST", name="Test list", privacy=PRIVACY_COLLABORATIVE)).json()["id"]
    await people.add("erin", made, 1)
    await people.add("bob", made, 2, 3)
    await people.add("erin", made, 4)

    async def said_of_erin():
        [event] = [one for one in await people.history("bob", made) if one["tmdb_id"] == 4]
        return event["username"], event["user_id"], event["unnamed"]

    assert (await people.ask("bob", "GET", f"/{made}")).json()["owner_username"] == "Erin"
    assert await said_of_erin() == ("Erin", erin, False)

    profile = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == erin))
    profile.account_active = False
    await db_session.commit()
    assert await said_of_erin() == (None, None, True)
