"""What TMDB says of the titles of the lists: asked as they come in, then every hour, never while a list is read."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.adult_mark import AdultSignal
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.social import PRIVACY_PRIVATE
from services import tmdb as tmdb_service
from services.portal import adult_in_lists, library_notifications
from services.settings import set_setting
from services.tmdb import TmdbUnavailable, TmdbUnknownTitle
from tests import _lists_adult_helpers as setup
from tests import test_lists_collaborative as bench
from tests._follows_helpers import told
from tests._lists_adult_helpers import (
    ADULT,
    BARE,
    DRAMA,
    TAGGED,
    from_before,
    id_of,
    known,
    signals,
)
from tests._postgres_database import needs_postgres

pytestmark = pytest.mark.asyncio
fresh_pace, people, shared, tmdb = bench.fresh_pace, bench.people, bench.shared, setup.tmdb


async def _aged(db, days: int) -> None:
    await db.execute(update(AdultSignal).values(asked_at=datetime.now(UTC) - timedelta(days=days)))
    await db.commit()


async def _landed(db, *numbers: int) -> None:
    db.add_all(
        EmbyTmdbIndex(emby_item_id=f"movie-{number}", tmdb_id=number, media_type="movie", title=f"Test Movie {number}")
        for number in numbers
    )
    await db.commit()


async def test_a_title_that_lands_unasked_about_is_asked_about_before_it_is_named(people, shared, tmdb, db_session):
    await from_before(db_session, shared, DRAMA)
    await _landed(db_session, 900)
    await library_notifications.announce_library_arrivals(db_session)
    await from_before(db_session, shared, ADULT)
    await _landed(db_session, ADULT, 901)

    await library_notifications.announce_library_arrivals(db_session)

    assert tmdb.asked == [ADULT]  # the other one is in no list
    assert await told(db_session, await id_of(db_session, "alice")) == []


async def test_every_title_of_a_large_arrival_is_asked_about(shared, tmdb, db_session):
    """Nobody waits behind it: what one gesture leaves to the next hour would be named here."""
    await _landed(db_session, 900)
    await library_notifications.announce_library_arrivals(db_session)
    numbers = range(100, 100 + library_notifications.MAX_TITLES_PER_PASS)
    tmdb.films |= dict.fromkeys(numbers, signals(adult=True))
    await from_before(db_session, shared, *numbers)
    await _landed(db_session, *numbers)

    await library_notifications.announce_library_arrivals(db_session)

    assert sorted(tmdb.asked) == list(numbers)
    assert await told(db_session, await id_of(db_session, "alice")) == []


async def test_a_title_is_asked_about_once_however_many_lists_take_it(people, shared, tmdb):
    await people.add("alice", shared, DRAMA)
    other = (await people.ask("alice", "POST", name="Other list", privacy=PRIVACY_PRIVATE)).json()["id"]
    await people.add("alice", other, DRAMA)
    assert tmdb.asked == [DRAMA]


async def test_reading_a_list_asks_tmdb_nothing(people, shared, tmdb, db_session):
    await from_before(db_session, shared, ADULT)
    assert set(await people.titles("bob", shared)) == {ADULT}  # nobody asked about it yet
    assert tmdb.asked == []


async def test_a_silent_tmdb_keeps_no_title_out(people, shared, tmdb, db_session):
    tmdb.films[ADULT] = TmdbUnavailable("tmdb_status_503")
    assert (await people.add("alice", shared, ADULT)).json()["added"] == 1
    assert await known(db_session) == {}

    tmdb.films[ADULT] = signals(adult=True)
    await adult_in_lists.ask_about_listed_titles(db_session)
    assert await people.titles("alice", shared) == {}


async def test_a_slow_tmdb_makes_nobody_wait(people, shared, monkeypatch, db_session):
    monkeypatch.setattr(adult_in_lists, "ADDING_WAIT_SECONDS", 0.05)

    async def slow(_media_type, tmdb_id, **_kwargs):
        if tmdb_id == DRAMA:
            await asyncio.sleep(60)
        return signals(adult=True)

    monkeypatch.setattr(adult_in_lists, "get_adult_signals", slow)
    async with asyncio.timeout(10):
        assert (await people.add("alice", shared, DRAMA, ADULT)).json()["added"] == 2
    assert await known(db_session) == {ADULT: (True, False)}  # what was answered by then is kept


async def test_one_title_tmdb_refuses_keeps_the_others_of_a_gesture(people, shared, tmdb, db_session):
    tmdb.films[DRAMA] = TmdbUnavailable("tmdb_status_500")
    await people.add("alice", shared, DRAMA, ADULT)
    assert set(await people.titles("alice", shared)) == {DRAMA}


async def test_the_words_are_read_in_the_language_of_the_portal(people, shared, tmdb, db_session):
    await set_setting(db_session, "portal.default_language", "fr")
    await people.add("alice", shared, DRAMA)
    assert tmdb.language == "fr-FR"
    await from_before(db_session, shared, ADULT)
    await adult_in_lists.ask_about_listed_titles(db_session)
    assert (tmdb.asked, tmdb.language) == ([DRAMA, ADULT], "fr-FR")


async def test_another_language_of_the_portal_asks_about_every_title_again(people, shared, tmdb, db_session):
    """The words that made one adult were read in the other one."""
    await set_setting(db_session, "portal.default_language", "en")
    tmdb.films[DRAMA] = signals(overview="A pornographic film.")
    await people.add("alice", shared, DRAMA)
    await set_setting(db_session, "portal.default_language", "fr")
    tmdb.films[DRAMA] = signals(overview="Une histoire.")

    for _ in range(2):
        await adult_in_lists.ask_about_listed_titles(db_session)

    assert (tmdb.asked, tmdb.language) == ([DRAMA, DRAMA], "fr-FR")
    assert set(await people.titles("alice", shared)) == {DRAMA}


async def test_many_titles_at_once_leave_the_rest_to_the_hourly_pass(people, shared, tmdb, db_session):
    numbers = range(100, 130)
    assert (await people.add("alice", shared, *numbers)).json()["added"] == 30
    assert sorted(tmdb.asked) == list(numbers)[:adult_in_lists.MAX_TITLES_COMING_IN]

    await adult_in_lists.ask_about_listed_titles(db_session)
    assert sorted(tmdb.asked) == list(numbers)
    # Nobody waits behind the pass: told to slow down, it does. A member goes on without the answer.
    assert (set(tmdb.patience[:-10]), set(tmdb.patience[-10:])) == ({False}, {True})


async def test_the_hourly_pass_starts_with_the_titles_never_asked_about(shared, tmdb, db_session):
    await from_before(db_session, shared, 10, 11, 12, 13)
    now = datetime.now(UTC)
    db_session.add_all(
        AdultSignal(
            tmdb_id=number, media_type="movie", is_adult=False, genreless=False, asked_in=tmdb_service.LANGUAGE,
            asked_at=now - timedelta(days=days),
        )
        for number, days in ((10, 30), (11, 40), (12, 1))
    )
    await db_session.commit()

    for _ in range(2):
        await adult_in_lists.ask_about_listed_titles(db_session)

    assert tmdb.asked == [13, 11, 10]


async def test_a_slow_tmdb_does_not_hold_the_next_pass_for_hours(shared, tmdb, db_session, monkeypatch):
    await from_before(db_session, shared, 10, 11, 12)
    monkeypatch.setattr(adult_in_lists, "PASS_SECONDS", 100)
    clock = iter((0, 0, 60, 120))
    monkeypatch.setattr(adult_in_lists, "monotonic", lambda: next(clock))

    await adult_in_lists.ask_about_listed_titles(db_session)

    assert tmdb.asked == [10, 11]


async def test_titles_tmdb_always_refuses_hold_none_back(shared, tmdb, db_session):
    """They came first, hour after hour, and stopped the pass before it reached any other."""
    await from_before(db_session, shared, *range(10, 30))
    for number in range(10, 16):
        tmdb.films[number] = TmdbUnavailable("tmdb_status_500")

    await adult_in_lists.ask_about_listed_titles(db_session)
    assert tmdb.asked == [10, 11, 12, 13, 14]  # that many silences in a row: it is down

    await adult_in_lists.ask_about_listed_titles(db_session)
    assert sorted(await known(db_session)) == list(range(16, 30))


async def test_silences_that_do_not_follow_each_other_stop_nothing(shared, tmdb, db_session):
    """Five refused here and there: TMDB is not down."""
    await from_before(db_session, shared, *range(10, 30))
    for number in range(10, 20, 2):
        tmdb.films[number] = TmdbUnavailable("tmdb_status_500")

    await adult_in_lists.ask_about_listed_titles(db_session)

    assert sorted(await known(db_session)) == [11, 13, 15, 17, *range(19, 30)]


async def test_the_titles_tmdb_was_silent_about_take_turns(shared, tmdb, db_session):
    """Behind five it always refuses, those it had missed once waited for a restart."""
    await from_before(db_session, shared, *range(10, 30))
    for number in range(10, 30):
        tmdb.films[number] = TmdbUnavailable("tmdb_status_503")
    for _ in range(4):
        await adult_in_lists.ask_about_listed_titles(db_session)
    assert tmdb.asked == list(range(10, 30))  # each of them before any again
    for number in range(15, 30):
        del tmdb.films[number]

    for _ in range(2):
        await adult_in_lists.ask_about_listed_titles(db_session)
    assert sorted(await known(db_session)) == list(range(15, 30))

    # One it answered about is no longer among the last.
    await from_before(db_session, shared, 40)
    await adult_in_lists.ask_about_listed_titles(db_session)
    await _aged(db_session, 30)
    tmdb.asked.clear()
    await adult_in_lists.ask_about_listed_titles(db_session)
    assert tmdb.asked == [*range(15, 30), 40, *range(10, 15)]


async def test_a_pass_cut_short_keeps_what_it_has_learnt(shared, tmdb, db_session):
    """The server stops while it asks."""
    await from_before(db_session, shared, 10, 11, 12)
    tmdb.films[12] = asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await adult_in_lists.ask_about_listed_titles(db_session)

    await db_session.rollback()
    assert sorted(await known(db_session)) == [10, 11]


async def test_a_title_without_genre_is_asked_about_again_the_next_day(shared, tmdb, db_session):
    await from_before(db_session, shared, DRAMA, BARE)
    await adult_in_lists.ask_about_listed_titles(db_session)
    await _aged(db_session, 2)
    tmdb.films[BARE] = signals()

    await adult_in_lists.ask_about_listed_titles(db_session)

    assert tmdb.asked == [DRAMA, BARE, BARE]
    assert await known(db_session) == {DRAMA: (False, False), BARE: (False, False)}


async def test_what_no_list_names_any_more_is_forgotten(shared, tmdb, db_session):
    await from_before(db_session, shared, 10)
    long_ago = datetime.now(UTC) - timedelta(days=30)
    db_session.add_all(
        AdultSignal(tmdb_id=number, media_type="movie", is_adult=True, genreless=False, asked_in="fr-FR", asked_at=long_ago)
        for number in (10, 99)
    )
    await db_session.commit()

    tmdb.films[10] = TmdbUnavailable("tmdb_request_failed")
    await adult_in_lists.ask_about_listed_titles(db_session)

    # The one of the list keeps what was known of it, TMDB being silent.
    assert await known(db_session) == {10: (True, False)}


async def test_a_title_gone_from_tmdb_is_not_asked_about_every_hour(shared, tmdb, db_session):
    await from_before(db_session, shared, 10)
    tmdb.films[10] = TmdbUnknownTitle("tmdb_status_404")

    for _ in range(2):
        await adult_in_lists.ask_about_listed_titles(db_session)

    assert (tmdb.asked, await known(db_session)) == ([10], {10: (False, False)})


async def test_an_adult_title_gone_from_tmdb_stays_hidden(people, shared, tmdb, db_session):
    await people.add("alice", shared, ADULT)
    await _aged(db_session, 30)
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
    assert (tmdb.asked, await known(db_session)) == ([], {})


async def test_a_key_taken_away_meanwhile_leaves_what_was_known(people, shared, monkeypatch, db_session):
    """No answer is not « nothing adult »: it was written over what TMDB had said, for a week."""
    await people.add("alice", shared, ADULT)
    await _aged(db_session, 30)
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    monkeypatch.setattr(tmdb_service, "_cached_key", "")
    monkeypatch.setattr(adult_in_lists, "get_adult_signals", tmdb_service.get_adult_signals)  # it finds no key

    await adult_in_lists.ask_about_listed_titles(db_session)
    added = await people.add("alice", shared, DRAMA, TAGGED)

    assert (added.status_code, added.json()["added"]) == (200, 2)
    assert await known(db_session) == {ADULT: (True, False)}


@needs_postgres
async def test_members_adding_the_same_titles_in_any_order_never_wait_for_each_other(db_session, tmdb):
    """Written in the order each brought them, two of them held what the other wanted."""
    async def answered(numbers: list[int]) -> None:
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            await adult_in_lists._keep(db, {(number, "movie"): {"is_adult": False, "genreless": False} for number in numbers}, "fr-FR")

    async with asyncio.timeout(60):
        for turn in range(15):
            numbers = list(range(turn * 40, turn * 40 + 40))
            await asyncio.gather(*(answered(numbers[::way]) for way in (1, -1) * 4))
    assert len(await known(db_session)) == 600
