"""What stays in memory, the TMDB lists and the titles confirmed by hand, follows each decision."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from constants.adult_marks import MARK_CONFIRMED, MARK_PENDING, MARK_REJECTED
from core import app_startup
from models.portal.adult_mark import AdultMark
from services.portal import adult_marks_cache
from services.portal.adult_marks import decide_mark
from services.portal.adult_marks_cache import confirmed_marks
from services.portal.discover_lists import (
    get_oscar_winners,
    get_popular_movies,
)
from tests._adult_marks_helpers import (
    add_mark,
    ids,
    serve_lists,
)


@pytest.fixture
def tmdb(monkeypatch):
    return serve_lists(monkeypatch)


async def _decide(db, mark, status: str) -> None:
    before = mark.status
    assert await decide_mark(db, mark.id, status=status, expected=before, admin_user_id=None) is None


@pytest.mark.parametrize("kept_list", [get_popular_movies, get_oscar_winners])
@pytest.mark.asyncio
async def test_a_decision_applies_at_once_to_a_list_in_memory_and_undoing_it_too(db_session, tmdb, kept_list):
    """Up to six hours in memory, and not one more call to TMDB."""
    mark = await add_mark(db_session, 1, status=MARK_PENDING)
    assert sorted(ids(await kept_list(db_session))) == [1, 2]
    asked = tmdb.get.await_count

    await _decide(db_session, mark, MARK_CONFIRMED)
    assert ids(await kept_list(db_session)) == [2]
    assert sorted(ids(await kept_list(db_session, include_adult=False))) == [2]

    await _decide(db_session, mark, MARK_REJECTED)
    assert sorted(ids(await kept_list(db_session))) == [1, 2]
    assert tmdb.get.await_count == asked


@pytest.mark.parametrize("before, after, shown", [
    (MARK_PENDING, MARK_CONFIRMED, [2]),
    (MARK_CONFIRMED, MARK_REJECTED, [1, 2]),
])
@pytest.mark.asyncio
async def test_a_list_being_built_during_the_decision_follows_it(db_session, tmdb, before, after, shown):
    mark = await add_mark(db_session, 1, status=before)
    answer = tmdb.get.return_value
    asked, release = asyncio.Event(), asyncio.Event()

    async def slow(*_args, **_kwargs):
        asked.set()
        await release.wait()
        return answer

    tmdb.get.side_effect = slow
    building = asyncio.create_task(get_popular_movies(db_session))
    await asyncio.wait_for(asked.wait(), timeout=5)
    await _decide(db_session, mark, after)
    release.set()

    assert ids(await building) == shown
    assert ids(await get_popular_movies(db_session)) == shown


@pytest.mark.asyncio
async def test_titles_that_cannot_be_read_are_never_taken_for_none(db_session, tmdb):
    """An error, not a list that would show them; the list itself stays in memory."""
    broken = AsyncMock(side_effect=RuntimeError("database down"))
    with patch("services.portal.discover_cache.confirmed_marks", broken), pytest.raises(RuntimeError):
        await get_popular_movies(db_session)

    assert ids(await get_popular_movies(db_session)) == [1, 2]
    assert tmdb.get.await_count == 1


@pytest.mark.asyncio
async def test_no_reader_asks_the_database_once_the_titles_are_known(db_session):
    mark = await add_mark(db_session, 1, status=MARK_PENDING)
    await adult_marks_cache.refresh_confirmed_marks(db_session)  # as at startup
    with patch.object(adult_marks_cache, "AsyncSessionLocal", side_effect=AssertionError("asked")):
        assert await confirmed_marks(db_session) == frozenset()
        await _decide(db_session, mark, MARK_CONFIRMED)
        assert await confirmed_marks(db_session) == {(1, "movie")}


@pytest.mark.asyncio
async def test_the_titles_are_known_before_the_first_visitor(db_session, monkeypatch):
    """The startup sequence reads them, every other step of it stubbed."""
    await add_mark(db_session, 1)
    for step in ("init_clients", "init_db", "apply_runtime_settings", "prime_watchlist_cache", "close_clients"):
        monkeypatch.setattr(app_startup, step, AsyncMock())
    for step in (
        "services.portal.achievements.seed_achievements", "services.portal.help_seed.ensure_seed",
        "services.portal.image_cache.refresh_enabled_flag", "services.portal.dns_cache.refresh_from_settings",
    ):
        monkeypatch.setattr(step, AsyncMock())
    monkeypatch.setattr(app_startup, "is_db_ready", lambda: True)
    monkeypatch.setattr(app_startup, "rotate_logs_if_needed", lambda: None)
    monkeypatch.setattr(app_startup, "engine", MagicMock(dispose=AsyncMock()))
    monkeypatch.setattr(app_startup, "_PROCESS_ROLE", "web")
    monkeypatch.setattr("core.database.AsyncSessionLocal", adult_marks_cache.AsyncSessionLocal)

    async with app_startup.lifespan(None):
        with patch.object(adult_marks_cache, "AsyncSessionLocal", side_effect=AssertionError("asked")):
            assert await confirmed_marks(db_session) == {(1, "movie")}


@pytest.mark.asyncio
async def test_of_two_reads_at_once_the_last_begun_is_kept(db_session):
    """The first may have read the database before a decision, and still end last."""
    started, release = asyncio.Event(), asyncio.Event()

    class SlowDatabase:
        async def execute(self, query):
            rows = (await db_session.execute(query)).all()
            started.set()
            await release.wait()
            return rows

    early = asyncio.create_task(adult_marks_cache.refresh_confirmed_marks(SlowDatabase()))
    await asyncio.wait_for(started.wait(), timeout=5)
    db_session.add(AdultMark(tmdb_id=1, media_type="movie", title="Test Movie", status=MARK_CONFIRMED))
    await db_session.commit()
    await adult_marks_cache.refresh_confirmed_marks(db_session)
    release.set()

    assert await early == frozenset()
    assert await confirmed_marks(db_session) == {(1, "movie")}


@pytest.mark.asyncio
async def test_a_decision_saved_is_not_told_as_failed(db_session, caplog):
    """Reading the titles again is the next reader's business, and it sees the decision."""
    mark = await add_mark(db_session, 1, status=MARK_PENDING)
    assert await confirmed_marks(db_session) == frozenset()

    broken = AsyncMock(side_effect=RuntimeError("database down"))
    with patch("services.portal.adult_marks.refresh_confirmed_marks", broken):
        await _decide(db_session, mark, MARK_CONFIRMED)

    assert "Decision saved" in caplog.text
    assert await confirmed_marks(db_session) == {(1, "movie")}


@pytest.mark.asyncio
async def test_a_decision_taken_in_another_process_is_known_a_minute_later(db_session, monkeypatch):
    """The background tasks announce the titles, and nobody tells them what the web server saved."""
    now = [1000.0]
    monkeypatch.setattr(adult_marks_cache, "monotonic", lambda: now[0], raising=False)
    mark = await add_mark(db_session, 1, status=MARK_PENDING)
    assert await confirmed_marks(db_session) == frozenset()

    mark.status = MARK_CONFIRMED  # without a word to the memory of this process
    await db_session.commit()
    now[0] += 59
    assert await confirmed_marks(db_session) == frozenset()
    now[0] += 1
    assert await confirmed_marks(db_session) == {(1, "movie")}


@pytest.mark.asyncio
async def test_the_titles_are_read_once_for_all_who_ask_when_the_minute_is_over(db_session, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(adult_marks_cache, "monotonic", lambda: now[0], raising=False)
    await add_mark(db_session, 1)
    await confirmed_marks(db_session)
    now[0] += 60

    reads = AsyncMock(wraps=adult_marks_cache.refresh_confirmed_marks)
    monkeypatch.setattr(adult_marks_cache, "refresh_confirmed_marks", reads)
    assert await asyncio.gather(*(confirmed_marks(db_session) for _ in range(5))) == [{(1, "movie")}] * 5
    assert reads.await_count == 1
