"""Searches ignore case and lists are in alphabetical order, whatever the alphabet.

On PostgreSQL only: the database of the application is made with ``--locale=C``, whose
``lower()`` stops at the letter Z. SQLite, which runs the other tests, has the same limit.
"""
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from core.any_alphabet import alphabetical, holds, same_text
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.admin import list_portal_users
from services.portal.admin_users import list_admin_users
from services.portal.exclusions import is_excluded, title_filters
from services.settings import set_setting
from services.stats_aggregator.activity import get_activity_history
from services.stats_aggregator.exclusions import add_exclusion
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres

TITLES = ["Zebra", "Élite", "alpha", "Über Test", "Тестовый фильм", "Δοκιμή", "ΟΔΥΣΣΕΙΑ", "100% Test_Movie"]
NOW = datetime(2026, 6, 1, 20, tzinfo=UTC)


async def _titles(db):
    for number, title in enumerate(TITLES):
        db.add(EmbyTmdbIndex(emby_item_id=str(number), tmdb_id=number + 1, media_type="movie", title=title))
    await db.commit()


async def _found(db, condition):
    return set((await db.scalars(select(EmbyTmdbIndex.title).where(condition))).all())


@needs_postgres
@pytest.mark.asyncio
@pytest.mark.parametrize(("typed", "expected"), [
    ("élite", "Élite"), ("ÉLI", "Élite"), ("über", "Über Test"), ("ТЕСТ", "Тестовый фильм"), ("тест", "Тестовый фильм"),
    # A sigma is another letter at the end of a word, whatever the word goes on to be.
    ("δοκι", "Δοκιμή"), ("ΟΔΥΣ", "ΟΔΥΣΣΕΙΑ"), ("οδυς", "ΟΔΥΣΣΕΙΑ"), ("ALPHA", "alpha"),
])
async def test_a_search_ignores_case_in_every_alphabet(db_session, typed, expected):
    await _titles(db_session)

    assert await _found(db_session, holds(EmbyTmdbIndex.title, typed)) == {expected}
    assert await _found(db_session, ~holds(EmbyTmdbIndex.title, typed)) == {*TITLES} - {expected}


@pytest.mark.asyncio
@pytest.mark.parametrize(("typed", "expected"), [
    ("0%", {"100% Test_Movie"}), ("test_", {"100% Test_Movie"}), ("a%a", set()), ("/", set()), ("\\", set()),
    ("test", {"100% Test_Movie", "Über Test"}),
])
async def test_the_signs_of_a_pattern_are_looked_for_as_they_are(db_session, typed, expected):
    await _titles(db_session)

    assert await _found(db_session, holds(EmbyTmdbIndex.title, typed)) == expected


@needs_postgres
@pytest.mark.asyncio
async def test_a_whole_title_is_the_same_in_another_case(db_session):
    await _titles(db_session)

    assert await _found(db_session, same_text(EmbyTmdbIndex.title, "éLITE")) == {"Élite"}
    assert await _found(db_session, same_text(EmbyTmdbIndex.title, "élit")) == set()


@needs_postgres
@pytest.mark.asyncio
async def test_an_accent_or_a_capital_sends_no_name_to_the_end(db_session):
    await _titles(db_session)

    names = (await db_session.scalars(select(EmbyTmdbIndex.title).order_by(alphabetical(EmbyTmdbIndex.title)))).all()
    assert names[:5] == ["100% Test_Movie", "alpha", "Élite", "Über Test", "Zebra"]


def _play(number, title):
    return PlaybackSession(
        session_key=f"s{number}", user_id="emby-alice", user_name="Élodie", item_id=str(number), item_name=title,
        item_type="Movie", started_at=NOW,
    )


@needs_postgres
@pytest.mark.asyncio
async def test_the_activity_is_searched_and_sorted(db_session):
    db_session.add_all([_play(number, title) for number, title in enumerate(TITLES)])
    await db_session.commit()

    found = await get_activity_history(db_session, search="тестовый")
    assert [row["title"] for row in found["items"]] == ["Тестовый фильм"]
    assert len((await get_activity_history(db_session, search="élodie"))["items"]) == len(TITLES)
    ordered = await get_activity_history(db_session, sort_by="title", sort_order="asc")
    assert [row["title"] for row in ordered["items"]][:5] == ["100% Test_Movie", "alpha", "Élite", "Über Test", "Zebra"]


@needs_postgres
@pytest.mark.asyncio
async def test_an_exclusion_excludes_the_same_titles_in_the_database_and_out_of_it(db_session):
    await _titles(db_session)
    await set_setting(db_session, "stats.exclusions", "[]")
    entries = [{"mode": "contains", "value": value} for value in ("élite", "ТЕСТ", "ΟΔΥΣ")]
    for entry in entries:
        await add_exclusion(db_session, **entry)

    kept = set((await db_session.scalars(select(EmbyTmdbIndex.title).where(*title_filters(EmbyTmdbIndex.title, entries)))).all())
    assert kept == {title for title in TITLES if not is_excluded(title, entries)} == {*TITLES} - {
        "Élite", "Тестовый фильм", "ΟΔΥΣΣΕΙΑ",
    }


@needs_postgres
@pytest.mark.asyncio
async def test_a_member_is_found_by_a_name_with_an_accent(db_session):
    await make_portal_user(db_session, username="member-one", display_name="Élodie", role="viewer")
    await make_portal_user(db_session, username="member-two", display_name="zoé", role="viewer")

    assert [row["display_name"] for row in (await list_admin_users(db_session, search="élo"))["items"]] == ["Élodie"]
    assert [row["display_name"] for row in (await list_admin_users(db_session))["items"]] == ["Élodie", "zoé"]
    assert (await list_portal_users(db_session, search="ZOÉ"))["total"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("asked", [
    {"tag": "Élèves"}, {"search": "#Élèves"}, {"search": "#élÈVES"}, {"tag": "famille"}, {"search": "#FAMILLE"},
])
async def test_a_member_is_found_by_a_tag_whatever_its_letters(db_session, asked):
    _, profile = await make_portal_user(db_session, username="member-one", display_name="Alice", role="viewer")
    _, other = await make_portal_user(db_session, username="member-two", display_name="Bob", role="viewer")
    profile.tags, other.tags = ["Famille", "Élèves"], ["Famille proche"]
    await db_session.commit()

    found = await list_admin_users(db_session, **asked)
    assert [row["display_name"] for row in found["items"]] == ["Alice"]
    assert found["total"] == 1


@pytest.mark.asyncio
async def test_the_tag_of_a_deleted_account_is_still_found_among_them(db_session):
    _, profile = await make_portal_user(db_session, username="member-one", display_name="Alice", role="viewer")
    profile.tags, profile.deleted_at = ["Élèves"], NOW
    await db_session.commit()

    for tag in ("Élèves", "élèves"):
        assert (await list_admin_users(db_session, tag=tag, include_deleted=True))["total"] == 1
        assert (await list_admin_users(db_session, tag=tag))["total"] == 0
