"""Who watched a film: administrators only, with the figures of Statistics."""
import pytest
from sqlalchemy import event

from services.stats import (
    add_exclusion,
    get_activity_grouped,
    get_playback_stats,
    get_user_profile,
    hide_user,
)
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._title_viewers_helpers import FILM_URL, TICK, film_viewers, index, play

pytestmark = pytest.mark.asyncio


# Who may ask


@pytest.mark.parametrize("role", ["viewer", "moderator"])
@pytest.mark.parametrize("url", [FILM_URL, FILM_URL.replace("movie", "tv"), FILM_URL.replace("movie", "music")])
async def test_a_member_gets_the_answer_of_an_unknown_title(client, db_session, role, url):
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="alice", role=role)
    await play(db_session, "alice")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))

    answer = await client.get(url)

    assert (answer.status_code, answer.json()) == (404, {"detail": "not_found"})


async def test_a_visitor_is_sent_to_the_sign_in(client):
    assert (await client.get(FILM_URL)).status_code == 401


async def test_an_administrator_reads_who_watched_the_film(client, db_session):
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="boss", role="admin")
    alice, _ = await make_portal_user(db_session, username="alice-login", display_name="Alice", is_public=False)
    await play(db_session, "alice-login", days=1)
    await play(db_session, "alice-login", days=4, share=0.25)
    client.cookies.set(PORTAL_COOKIE, portal_token("boss"))

    answer = await client.get(FILM_URL)

    assert answer.status_code == 200
    assert answer.json() == {"episodes_available": None, "viewers": [{
        "user_id": alice.id, "display_name": "Alice", "badge": None, "avatar_url": None, "tier": "bronze",
        "progress": 100, "episodes_seen": None, "completions": 1, "imported": 0, "launches": 2,
        "watched_seconds": 7500, "last_watched_at": "2026-03-05T20:00:00+00:00",
    }]}
    assert "alice-login" not in answer.text


@pytest.mark.parametrize("tmdb_id", ["0", "99999999999", "abc"])
async def test_a_number_that_names_no_title_is_refused(client, db_session, tmdb_id):
    await make_portal_user(db_session, username="boss", role="admin")
    client.cookies.set(PORTAL_COOKIE, portal_token("boss"))

    assert (await client.get(f"/api/portal/catalog/viewers/movie/{tmdb_id}")).status_code == 422


# The figures


async def test_the_figures_are_those_of_statistics(db_session):
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="alice")
    await make_portal_user(db_session, username="bob")
    for days, share, watched in ((0, 1.0, 5700), (1, 0.4, 1234), (9, 1.0, 5999)):
        await play(db_session, "alice", days=days, share=share, watched=watched)
    await play(db_session, "bob", share=0.1)
    await play(db_session, "alice", item="other", item_name="Other Movie", days=3)

    found = await film_viewers(db_session)
    alice, bob = found["alice"], found["bob"]

    # Activity: the plays of one person on one title, added up.
    runs = [
        run for run in (await get_activity_grouped(db_session, search="Test Movie"))["items"]
        if run["user"] == "alice"
    ]
    assert alice["launches"] == sum(run["session_count"] for run in runs) == 3
    assert alice["watched_seconds"] * TICK == sum(
        session["session_ticks"] for run in runs for session in run["sessions"]
    ) == 12933 * TICK
    assert alice["last_watched_at"].startswith(max(run["started_at"] for run in runs))
    # The person's own card, then the title's one, everyone together.
    top = {film["name"]: film["plays"] for film in (await get_user_profile(db_session, "emby-alice"))["top_movies"]}
    assert top["Test Movie"] == alice["launches"]
    films = {film["name"]: film["ticks"] for film in (await get_playback_stats(db_session, days=0))["top_movies"]}
    assert films["Test Movie"] == (alice["watched_seconds"] + bob["watched_seconds"]) * TICK


async def test_started_is_not_watched_and_the_latest_comes_first(db_session):
    await index(db_session, "film-1")
    for name in ("alice", "bob", "carol"):
        await make_portal_user(db_session, username=name)
    await play(db_session, "alice", days=1)
    await play(db_session, "bob", days=5, share=0.3)
    await play(db_session, "bob", days=2, share=0.62)
    # Skipped to the credits: the end was reached, the film was not watched.
    await play(db_session, "carol", days=3, share=1.0, watched=60, done=False)

    found = await film_viewers(db_session)

    assert list(found) == ["bob", "carol", "alice"]
    assert [(v["completions"], v["launches"], v["progress"]) for v in found.values()] == [
        (0, 2, 62), (0, 1, 99), (1, 1, 100),
    ]


async def test_an_imported_play_has_no_known_end(db_session):
    """Watched whole or not, the other tool did not say: the page does not either."""
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="alice")
    await play(db_session, "alice", imported=True)

    alice = (await film_viewers(db_session))["alice"]
    assert (alice["progress"], alice["completions"], alice["imported"], alice["launches"]) == (None, 0, 1, 1)
    assert alice["watched_seconds"] == 6000

    await play(db_session, "alice", days=1, share=0.4)
    assert (await film_viewers(db_session))["alice"]["progress"] == 40
    await play(db_session, "alice", days=2)
    alice = (await film_viewers(db_session))["alice"]
    assert (alice["progress"], alice["completions"], alice["imported"], alice["launches"]) == (100, 1, 1, 3)


async def test_what_statistics_leaves_out_is_left_out(db_session):
    await index(db_session, "film-1")
    for name in ("alice", "bob"):
        await make_portal_user(db_session, username=name)
        await play(db_session, name)

    await hide_user(db_session, "emby-bob")
    assert list(await film_viewers(db_session)) == ["alice"]

    await add_exclusion(db_session, "contains", "test mov")
    assert await film_viewers(db_session) == {}


async def test_the_history_is_read_once_however_many_watched(db_session):
    await index(db_session, "film-1")
    await make_portal_user(db_session, username="viewer-0")
    await play(db_session, "viewer-0")
    seen = []

    def listener(_conn, _cursor, statement, *_):
        seen.append(statement)

    async def reads() -> int:
        seen.clear()
        event.listen(db_session.get_bind(), "before_cursor_execute", listener)
        try:
            await film_viewers(db_session)
        finally:
            event.remove(db_session.get_bind(), "before_cursor_execute", listener)
        assert sum("FROM users JOIN user_profiles ON" in query for query in seen) == 1
        return len(seen)

    alone = await reads()
    for n in range(1, 8):
        await make_portal_user(db_session, username=f"viewer-{n}")
        await play(db_session, f"viewer-{n}", days=n)
    assert await reads() == alone
