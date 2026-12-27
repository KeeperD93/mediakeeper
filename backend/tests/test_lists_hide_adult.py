"""The adult titles of a list are hidden from whoever hides these titles, its owner included, and stay in it.

What TMDB says of a title is asked as it comes in, then every hour, never while a list is read.
"""
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.adult_marks import MARK_REJECTED
from constants.notifications import NOTIF_LIST_ITEM_AVAILABLE, NOTIF_LIST_TITLE_ADDED
from models.portal.adult_mark import AdultSignal
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    PRIVACY_PRIVATE,
    UserList,
    UserListItem,
)
from models.user import User
from services.portal import adult_in_lists, library_notifications, lists_query
from services.portal.admin_settings import HIDE_GENRELESS_SETTING
from services.settings import set_setting
from services.tmdb import TmdbUnavailable, TmdbUnknownTitle
from tests import test_lists_collaborative as bench
from tests._adult_marks_helpers import add_mark
from tests._follows_helpers import told
from tests._postgres_database import needs_postgres

pytestmark = pytest.mark.asyncio
fresh_pace, people, shared = bench.fresh_pace, bench.people, bench.shared

DRAMA, ADULT, TAGGED, WORDED, BARE = 1, 2, 3, 4, 5
KEYWORD_OF_PORNOGRAPHY = 445


def _signals(**said) -> dict:
    return {
        "adult": False, "title": "Test Movie", "original_title": "", "overview": "A story.", "genres": [18],
        "keyword_ids": set(), **said,
    }


class Tmdb:
    """What it says of each film, or the error it answers with. ``asked``: each one it was asked about."""

    def __init__(self) -> None:
        self.asked: list[int] = []
        self.films: dict[int, dict | Exception] = {
            ADULT: _signals(adult=True),
            TAGGED: _signals(keyword_ids={KEYWORD_OF_PORNOGRAPHY}),
            WORDED: _signals(overview="A pornographic film."),
            BARE: _signals(genres=[]),
        }

    async def signals(self, _media_type, tmdb_id, db, *, strict, language, patient=False) -> dict:
        assert strict
        assert not db.in_transaction(), "a connection is held while TMDB answers"
        self.asked.append(tmdb_id)
        self.language = language
        said = self.films.get(tmdb_id, _signals())
        if isinstance(said, Exception):
            raise said
        return said


@pytest.fixture(autouse=True)
def tmdb(monkeypatch) -> Tmdb:
    tmdb = Tmdb()

    async def key(_db) -> str:
        return "test-key"

    monkeypatch.setattr(adult_in_lists, "get_adult_signals", tmdb.signals)
    monkeypatch.setattr(adult_in_lists, "_get_tmdb_key", key)
    monkeypatch.setattr(adult_in_lists, "_unanswered", set())
    return tmdb


@pytest.fixture
async def carol_shows_them(people, db_session) -> None:
    await _shows_adult(db_session, "carol")


async def _id_of(db, name: str) -> int:
    return await db.scalar(select(User.id).where(User.username == name))


async def _shows_adult(db, name: str, shows: bool = True) -> None:
    await db.execute(update(UserProfile).where(UserProfile.user_id == await _id_of(db, name)).values(hide_adult=not shows))
    await db.commit()


async def _from_before(db, list_id: int, *numbers: int) -> None:
    """Titles a list has held since a version that asked nothing about them."""
    db.add_all(
        UserListItem(list_id=list_id, tmdb_id=number, media_type="movie", title=f"Test Movie {number}", poster_url=f"/{number}.jpg")
        for number in numbers
    )
    await db.commit()


async def _known(db) -> dict[int, tuple[bool, bool]]:
    rows = await db.scalars(select(AdultSignal).order_by(AdultSignal.tmdb_id).execution_options(populate_existing=True))
    return {one.tmdb_id: (one.is_adult, one.genreless) for one in rows}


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
    await people.add("alice", shared, ADULT)
    db_session.add(UserListItem(list_id=shared, tmdb_id=ADULT, media_type="tv", title="Test Show"))
    await db_session.commit()

    page = (await people.ask("alice", "GET", f"/{shared}")).json()
    assert [(one["tmdb_id"], one["media_type"]) for one in page["items"]] == [(ADULT, "tv")]


async def test_the_counts_and_the_posters_say_no_more_than_the_page(people, shared, carol_shows_them, db_session):
    await _from_before(db_session, shared, DRAMA, ADULT)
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
    await _from_before(db_session, shared, *range(1, 11))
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
    [(kind, line)] = await told(db_session, await _id_of(db_session, "alice"))
    assert (kind, line["count"], line["title"]) == (NOTIF_LIST_TITLE_ADDED, 2, "Test list")


async def test_a_title_that_lands_is_told_to_whoever_sees_it_in_the_list(people, shared, carol_shows_them, db_session):
    await people.add("carol", shared, ADULT)
    db_session.add(EmbyTmdbIndex(emby_item_id="movie-0", tmdb_id=900, media_type="movie", title="Test Movie"))
    await db_session.commit()
    await library_notifications.announce_library_arrivals(db_session)  # what is there already is no news
    db_session.add(EmbyTmdbIndex(emby_item_id="movie-2", tmdb_id=ADULT, media_type="movie", title="Test Movie 2"))
    await db_session.commit()

    await library_notifications.announce_library_arrivals(db_session)

    assert [kind for kind, _ in await told(db_session, await _id_of(db_session, "carol"))] == [NOTIF_LIST_ITEM_AVAILABLE]
    assert [kind for kind, _ in await told(db_session, await _id_of(db_session, "alice"))] == [NOTIF_LIST_TITLE_ADDED]


async def test_a_title_that_lands_unasked_about_is_asked_about_before_it_is_named(people, shared, tmdb, db_session):
    await _from_before(db_session, shared, DRAMA)
    db_session.add(EmbyTmdbIndex(emby_item_id="movie-0", tmdb_id=900, media_type="movie", title="Test Movie"))
    await db_session.commit()
    await library_notifications.announce_library_arrivals(db_session)
    await _from_before(db_session, shared, ADULT)
    db_session.add_all(
        EmbyTmdbIndex(emby_item_id=f"movie-{number}", tmdb_id=number, media_type="movie", title=f"Test Movie {number}")
        for number in (ADULT, 901)
    )
    await db_session.commit()

    await library_notifications.announce_library_arrivals(db_session)

    assert tmdb.asked == [ADULT]  # the other one is in no list
    assert await told(db_session, await _id_of(db_session, "alice")) == []


async def test_whoever_moderates_reads_how_many_titles_a_list_really_holds(people, shared, db_session):
    await _from_before(db_session, shared, ADULT, TAGGED)
    await adult_in_lists.ask_about_listed_titles(db_session)

    [one] = (await lists_query.get_moderation_lists(db_session, await _id_of(db_session, "bob")))["items"]
    assert (one["item_count"], one["preview_posters"]) == (2, [])


async def test_a_title_is_asked_about_once_however_many_lists_take_it(people, shared, tmdb):
    await people.add("alice", shared, DRAMA)
    other = (await people.ask("alice", "POST", name="Other list", privacy=PRIVACY_PRIVATE)).json()["id"]
    await people.add("alice", other, DRAMA)
    assert tmdb.asked == [DRAMA]


async def test_reading_a_list_asks_tmdb_nothing(people, shared, tmdb, db_session):
    await _from_before(db_session, shared, ADULT)
    assert set(await people.titles("bob", shared)) == {ADULT}  # nobody asked about it yet
    assert tmdb.asked == []


async def test_a_silent_tmdb_keeps_no_title_out(people, shared, tmdb, db_session):
    tmdb.films[ADULT] = TmdbUnavailable("tmdb_status_503")
    assert (await people.add("alice", shared, ADULT)).json()["added"] == 1
    assert await _known(db_session) == {}

    tmdb.films[ADULT] = _signals(adult=True)
    await adult_in_lists.ask_about_listed_titles(db_session)
    assert await people.titles("alice", shared) == {}


async def test_a_slow_tmdb_makes_nobody_wait(people, shared, monkeypatch, db_session):
    monkeypatch.setattr(adult_in_lists, "ADDING_WAIT_SECONDS", 0.05)

    async def slow(_media_type, tmdb_id, *_args, **_kwargs):
        if tmdb_id == DRAMA:
            await adult_in_lists.asyncio.sleep(60)
        return _signals(adult=True)

    monkeypatch.setattr(adult_in_lists, "get_adult_signals", slow)
    async with adult_in_lists.asyncio.timeout(10):
        assert (await people.add("alice", shared, DRAMA, ADULT)).json()["added"] == 2
    assert await _known(db_session) == {ADULT: (True, False)}  # what was answered by then is kept


async def test_one_title_tmdb_refuses_keeps_the_others_of_a_gesture(people, shared, tmdb, db_session):
    tmdb.films[DRAMA] = TmdbUnavailable("tmdb_status_500")
    await people.add("alice", shared, DRAMA, ADULT)
    assert set(await people.titles("alice", shared)) == {DRAMA}


async def test_the_words_are_read_in_the_language_of_the_portal(people, shared, tmdb, db_session):
    await set_setting(db_session, "portal.default_language", "fr")
    await people.add("alice", shared, DRAMA)
    assert tmdb.language == "fr-FR"
    await _from_before(db_session, shared, ADULT)
    await adult_in_lists.ask_about_listed_titles(db_session)
    assert (tmdb.asked, tmdb.language) == ([DRAMA, ADULT], "fr-FR")


async def test_many_titles_at_once_leave_the_rest_to_the_hourly_pass(people, shared, tmdb, db_session):
    numbers = range(100, 130)
    assert (await people.add("alice", shared, *numbers)).json()["added"] == 30
    assert sorted(tmdb.asked) == list(numbers)[:adult_in_lists.MAX_TITLES_COMING_IN]

    await adult_in_lists.ask_about_listed_titles(db_session)
    assert sorted(tmdb.asked) == list(numbers)


async def test_the_hourly_pass_starts_with_the_titles_never_asked_about(shared, tmdb, db_session):
    await _from_before(db_session, shared, 10, 11, 12, 13)
    now = datetime.now(UTC)
    db_session.add_all(
        AdultSignal(tmdb_id=number, media_type="movie", is_adult=False, genreless=False, asked_at=now - timedelta(days=days))
        for number, days in ((10, 30), (11, 40), (12, 1))
    )
    await db_session.commit()

    for _ in range(2):
        await adult_in_lists.ask_about_listed_titles(db_session)

    assert tmdb.asked == [13, 11, 10]


async def test_a_slow_tmdb_does_not_hold_the_next_pass_for_hours(shared, tmdb, db_session, monkeypatch):
    await _from_before(db_session, shared, 10, 11, 12)
    monkeypatch.setattr(adult_in_lists, "PASS_SECONDS", 100)
    clock = iter((0, 0, 60, 120))
    monkeypatch.setattr(adult_in_lists, "monotonic", lambda: next(clock))

    await adult_in_lists.ask_about_listed_titles(db_session)

    assert tmdb.asked == [10, 11]


async def test_titles_tmdb_always_refuses_hold_none_back(shared, tmdb, db_session):
    """They came first, hour after hour, and stopped the pass before it reached any other."""
    await _from_before(db_session, shared, *range(10, 30))
    for number in range(10, 16):
        tmdb.films[number] = TmdbUnavailable("tmdb_status_500")

    await adult_in_lists.ask_about_listed_titles(db_session)
    assert tmdb.asked == [10, 11, 12, 13, 14]  # that many silences in a row: it is down

    await adult_in_lists.ask_about_listed_titles(db_session)
    assert sorted(await _known(db_session)) == list(range(16, 30))


async def test_a_title_without_genre_is_asked_about_again_the_next_day(shared, tmdb, db_session):
    await _from_before(db_session, shared, DRAMA, BARE)
    await adult_in_lists.ask_about_listed_titles(db_session)
    await db_session.execute(update(AdultSignal).values(asked_at=datetime.now(UTC) - timedelta(days=2)))
    await db_session.commit()
    tmdb.films[BARE] = _signals()

    await adult_in_lists.ask_about_listed_titles(db_session)

    assert tmdb.asked == [DRAMA, BARE, BARE]
    assert await _known(db_session) == {DRAMA: (False, False), BARE: (False, False)}


async def test_what_no_list_names_any_more_is_forgotten(shared, tmdb, db_session):
    await _from_before(db_session, shared, 10)
    long_ago = datetime.now(UTC) - timedelta(days=30)
    db_session.add_all(
        AdultSignal(tmdb_id=number, media_type="movie", is_adult=True, genreless=False, asked_at=long_ago) for number in (10, 99)
    )
    await db_session.commit()

    tmdb.films[10] = TmdbUnavailable("tmdb_request_failed")
    await adult_in_lists.ask_about_listed_titles(db_session)

    # The one of the list keeps what was known of it, TMDB being silent.
    assert await _known(db_session) == {10: (True, False)}


async def test_a_title_gone_from_tmdb_is_not_asked_about_every_hour(shared, tmdb, db_session):
    await _from_before(db_session, shared, 10)
    tmdb.films[10] = TmdbUnknownTitle("tmdb_status_404")

    for _ in range(2):
        await adult_in_lists.ask_about_listed_titles(db_session)

    assert (tmdb.asked, await _known(db_session)) == ([10], {10: (False, False)})


async def test_an_adult_title_gone_from_tmdb_stays_hidden(people, shared, tmdb, db_session):
    await people.add("alice", shared, ADULT)
    await db_session.execute(update(AdultSignal).values(asked_at=datetime.now(UTC) - timedelta(days=30)))
    await db_session.commit()
    tmdb.films[ADULT] = TmdbUnknownTitle("tmdb_status_404")

    for _ in range(2):
        await adult_in_lists.ask_about_listed_titles(db_session)

    assert tmdb.asked == [ADULT, ADULT]  # as it came in, then once more
    assert await people.titles("alice", shared) == {}


async def test_without_a_tmdb_key_nothing_is_taken_as_known(people, shared, monkeypatch, tmdb, db_session):
    async def no_key(_db) -> str:
        return ""

    monkeypatch.setattr(adult_in_lists, "_get_tmdb_key", no_key)
    await people.add("alice", shared, ADULT)
    await adult_in_lists.ask_about_listed_titles(db_session)
    assert (tmdb.asked, await _known(db_session)) == ([], {})


@needs_postgres
async def test_members_adding_the_same_titles_in_any_order_never_wait_for_each_other(db_session, tmdb):
    """Written in the order each brought them, two of them held what the other wanted."""
    async def answered(numbers: list[int]) -> None:
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            await adult_in_lists._keep(db, {(number, "movie"): {"is_adult": False, "genreless": False} for number in numbers})

    async with adult_in_lists.asyncio.timeout(60):
        for turn in range(15):
            numbers = list(range(turn * 40, turn * 40 + 40))
            await adult_in_lists.asyncio.gather(*(answered(numbers[::way]) for way in (1, -1) * 4))
    assert len(await _known(db_session)) == 600


async def test_the_owner_keeps_every_title(people, shared, db_session):
    """Hiding takes nothing out: the list holds them for whoever sees them, or for later."""
    await people.add("alice", shared, DRAMA, ADULT)
    assert set(await people.titles("alice", shared)) == {DRAMA}
    assert await db_session.scalar(select(func.count(UserListItem.id)).where(UserListItem.list_id == shared)) == 2

    await _shows_adult(db_session, "alice")
    assert set(await people.titles("alice", shared)) == {DRAMA, ADULT}
    assert (await db_session.get(UserList, shared)).privacy == PRIVACY_COLLABORATIVE
