"""The adult titles of a list are hidden from whoever hides these titles, its owner included, and stay in it."""
import json

import pytest
from sqlalchemy import func, select

from constants.adult_marks import MARK_REJECTED
from constants.notifications import NOTIF_LIST_ITEM_AVAILABLE, NOTIF_LIST_TITLE_ADDED
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    UserList,
    UserListItem,
)
from services.portal import adult_in_lists, library_notifications, lists_query
from services.portal.admin_settings import HIDE_GENRELESS_SETTING
from services.settings import set_setting
from tests import _lists_adult_helpers as setup
from tests import test_lists_collaborative as bench
from tests._adult_marks_helpers import add_mark
from tests._follows_helpers import told
from tests._lists_adult_helpers import (
    ADULT,
    BARE,
    DRAMA,
    TAGGED,
    WORDED,
    from_before,
    id_of,
    shows_adult,
)

pytestmark = pytest.mark.asyncio
fresh_pace, people, shared, tmdb = bench.fresh_pace, bench.people, bench.shared, setup.tmdb


@pytest.fixture
async def carol_shows_them(people, db_session) -> None:
    await shows_adult(db_session, "carol")


async def test_each_net_of_the_catalog_hides_the_title_from_whoever_hides_these(people, shared, carol_shows_them):
    await people.add("carol", shared, DRAMA, ADULT, TAGGED, WORDED, BARE)

    assert set(await people.titles("bob", shared)) == {DRAMA}
    assert set(await people.titles("carol", shared)) == {DRAMA, ADULT, TAGGED, WORDED, BARE}


async def test_a_title_without_genre_follows_the_choice_of_the_administrator(people, shared, carol_shows_them, db_session):
    await people.add("carol", shared, DRAMA, BARE)
    assert set(await people.titles("bob", shared)) == {DRAMA}

    await set_setting(db_session, HIDE_GENRELESS_SETTING, "false")
    assert set(await people.titles("bob", shared)) == {DRAMA, BARE}


async def test_what_an_administrator_confirms_hides_at_once_and_comes_back_undone(people, shared, db_session):
    await people.add("alice", shared, DRAMA)
    mark = await add_mark(db_session, DRAMA)
    assert await people.titles("alice", shared) == {}

    mark.status = MARK_REJECTED
    await db_session.commit()
    assert set(await people.titles("alice", shared)) == {DRAMA}


async def test_a_series_is_not_taken_for_the_film_of_the_same_number(people, shared, db_session):
    """Whether TMDB said it of the film, or an administrator."""
    await people.add("alice", shared, DRAMA, ADULT)
    await add_mark(db_session, DRAMA)
    db_session.add_all(UserListItem(list_id=shared, tmdb_id=number, media_type="tv", title="Test Show") for number in (DRAMA, ADULT))
    await db_session.commit()

    page = (await people.ask("alice", "GET", f"/{shared}")).json()
    assert sorted((one["tmdb_id"], one["media_type"]) for one in page["items"]) == [(DRAMA, "tv"), (ADULT, "tv")]


async def test_the_counts_and_the_posters_say_no_more_than_the_page(people, shared, carol_shows_them, db_session):
    await from_before(db_session, shared, DRAMA, ADULT)
    await adult_in_lists.ask_about_listed_titles(db_session)

    async def shown(name: str, path: str) -> tuple[int, list[str]]:
        [one] = (await people.ask(name, "GET", path)).json()["items"]
        return one["item_count"], one["preview_posters"]

    assert await shown("bob", "/public") == (1, ["/1.jpg"])
    count, posters = await shown("carol", "/public")
    assert (count, sorted(posters)) == (2, ["/1.jpg", "/2.jpg"])
    # Next to the button that deletes it, its owner reads how many titles it really holds.
    assert await shown("alice", "") == (2, ["/1.jpg"])

    page = (await people.ask("bob", "GET", f"/{shared}")).json()
    assert (page["item_count"], page["preview_posters"], page["items_total"], len(page["items"])) == (1, ["/1.jpg"], 1, 1)
    page = (await people.ask("alice", "GET", f"/{shared}")).json()
    assert (page["item_count"], page["items_total"]) == (2, 1)


async def test_whoever_reads_a_list_is_told_how_many_titles_are_hidden_from_them(people, shared, carol_shows_them):
    """Bob may have just added one: without a word, it would seem lost."""
    await people.add("carol", shared, DRAMA, ADULT, TAGGED)
    hidden = {name: (await people.ask(name, "GET", f"/{shared}")).json()["items_hidden"] for name in ("alice", "bob", "carol")}
    assert hidden == {"alice": 2, "bob": 2, "carol": 0}


async def test_the_pages_of_a_list_follow_each_other_without_a_gap(people, shared, db_session):
    await from_before(db_session, shared, *range(1, 11))
    await adult_in_lists.ask_about_listed_titles(db_session)

    seen = []
    for page in (1, 2, 3):
        said = (await people.ask("bob", "GET", f"/{shared}?page={page}&page_size=2&sort=tmdb_asc")).json()
        assert said["items_total"] == 6
        seen += [one["tmdb_id"] for one in said["items"]]
    assert seen == [DRAMA, 6, 7, 8, 9, 10]


async def test_the_history_and_the_exports_leave_it_out(people, shared, carol_shows_them):
    await people.add("carol", shared, DRAMA, ADULT)
    await people.ask("carol", "DELETE", f"/{shared}/items", items=[bench.film(ADULT)])
    await people.add("carol", shared, TAGGED)

    def titles(rows):
        return sorted((one["action"], one["tmdb_id"]) for one in rows if one["tmdb_id"])

    assert titles(await people.history("alice", shared)) == [("added", DRAMA)]
    assert titles(await people.history("carol", shared)) == [("added", DRAMA), ("added", ADULT), ("added", TAGGED), ("removed", ADULT)]

    exported = json.loads((await people.ask("bob", "GET", f"/{shared}/export")).content)
    assert [one["tmdb_id"] for one in exported["items"]] == [DRAMA]
    table = (await people.ask("bob", "GET", f"/{shared}/export?fmt=csv")).text
    assert ("Test Movie 1" in table, "Test Movie 3" in table) == (True, False)


async def test_a_copy_holds_what_its_author_saw(people, shared, carol_shows_them, db_session):
    await people.add("carol", shared, DRAMA, ADULT)

    copy = (await people.ask("bob", "POST", f"/{shared}/copy", new_name="Copy")).json()

    assert copy["items_copied"] == 1
    held = await db_session.scalars(select(UserListItem.tmdb_id).where(UserListItem.list_id == copy["id"]))
    assert list(held) == [DRAMA]


async def test_the_owner_hears_that_their_list_fills_and_of_no_name(people, shared, carol_shows_them, db_session):
    """They answer for it: whoever shows these titles reads them under their name."""
    await people.add("carol", shared, ADULT, TAGGED)
    [(kind, line)] = await told(db_session, await id_of(db_session, "alice"))
    assert (kind, line["count"], line["title"]) == (NOTIF_LIST_TITLE_ADDED, 2, "Test list")


async def test_a_title_that_lands_is_told_to_whoever_sees_it_in_the_list(people, shared, carol_shows_them, db_session):
    await people.add("carol", shared, ADULT)
    db_session.add(EmbyTmdbIndex(emby_item_id="movie-0", tmdb_id=900, media_type="movie", title="Test Movie"))
    await db_session.commit()
    await library_notifications.announce_library_arrivals(db_session)  # what is there already is no news
    db_session.add(EmbyTmdbIndex(emby_item_id="movie-2", tmdb_id=ADULT, media_type="movie", title="Test Movie 2"))
    await db_session.commit()

    await library_notifications.announce_library_arrivals(db_session)

    assert [kind for kind, _ in await told(db_session, await id_of(db_session, "carol"))] == [NOTIF_LIST_ITEM_AVAILABLE]
    assert [kind for kind, _ in await told(db_session, await id_of(db_session, "alice"))] == [NOTIF_LIST_TITLE_ADDED]


async def test_an_owner_who_shows_these_titles_is_told_of_the_one_that_lands(shared, db_session):
    """Whoever put it there may be somebody else, or gone."""
    await shows_adult(db_session, "alice")
    await from_before(db_session, shared, ADULT)
    db_session.add(EmbyTmdbIndex(emby_item_id="movie-0", tmdb_id=900, media_type="movie", title="Test Movie"))
    await db_session.commit()
    await library_notifications.announce_library_arrivals(db_session)
    db_session.add(EmbyTmdbIndex(emby_item_id="movie-2", tmdb_id=ADULT, media_type="movie", title="Test Movie 2"))
    await db_session.commit()

    await library_notifications.announce_library_arrivals(db_session)

    assert [kind for kind, _ in await told(db_session, await id_of(db_session, "alice"))] == [NOTIF_LIST_ITEM_AVAILABLE]


async def test_whoever_moderates_reads_how_many_titles_a_list_really_holds(people, shared, db_session):
    await from_before(db_session, shared, ADULT, TAGGED)
    await adult_in_lists.ask_about_listed_titles(db_session)

    [one] = (await lists_query.get_moderation_lists(db_session, await id_of(db_session, "bob")))["items"]
    assert (one["item_count"], one["preview_posters"]) == (2, [])


async def test_the_owner_keeps_every_title(people, shared, db_session):
    """Hiding takes nothing out: the list holds them for whoever sees them, or for later."""
    await people.add("alice", shared, DRAMA, ADULT)
    assert set(await people.titles("alice", shared)) == {DRAMA}
    assert await db_session.scalar(select(func.count(UserListItem.id)).where(UserListItem.list_id == shared)) == 2

    await shows_adult(db_session, "alice")
    assert set(await people.titles("alice", shared)) == {DRAMA, ADULT}
    assert (await db_session.get(UserList, shared)).privacy == PRIVACY_COLLABORATIVE
