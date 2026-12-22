"""Who watched a series: finished episodes among those the library holds, versions together."""
import pytest

from services.portal.title_viewers import get_title_viewers
from services.stats import get_playback_stats, get_user_profile
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._title_viewers_helpers import (
    SERIES_ID,
    SERIES_URL,
    TICK,
    episode,
    index,
    play,
    serve_episodes,
    watch_episode,
)

pytestmark = pytest.mark.asyncio

FOUR = [episode(1, 1), episode(1, 2), episode(2, 1), episode(2, 2)]


@pytest.fixture
async def alice(db_session):
    await index(db_session, "show-1", tmdb_id=SERIES_ID, media_type="tv", title="Test Series")
    return (await make_portal_user(db_session, username="alice"))[0]


async def _alice(db) -> tuple[dict, int | None]:
    answer = await get_title_viewers(db, "tv", SERIES_ID, "fr")
    (viewer,) = answer["viewers"]
    return viewer, answer["episodes_available"]


async def test_the_bar_counts_finished_episodes_among_those_available(db_session, monkeypatch, alice):
    serve_episodes(monkeypatch, {"show-1": [*FOUR, episode(2, 3, missing=True), episode(0, 1)]})
    await watch_episode(db_session, "alice", 1, 1)
    await watch_episode(db_session, "alice", 1, 1, days=1)  # again
    await watch_episode(db_session, "alice", 1, 2, days=2, share=0.5)
    await watch_episode(db_session, "alice", 0, 1, days=3)

    viewer, available = await _alice(db_session)

    assert available == 4
    assert (viewer["episodes_seen"], viewer["progress"]) == (1, 25)
    assert (viewer["completions"], viewer["launches"]) == (3, 4)


async def test_the_figures_are_those_of_statistics(db_session, monkeypatch, alice):
    serve_episodes(monkeypatch, {"show-1": FOUR})
    for days, (number, seconds) in enumerate([(1, 1500), (2, 700), (2, 1300)]):
        await watch_episode(db_session, "alice", 1, number, days=days, watched=seconds)

    viewer, _ = await _alice(db_session)

    (series,) = (await get_playback_stats(db_session, days=0))["top_series"]
    assert viewer["watched_seconds"] * TICK == series["ticks"] == 3500 * TICK
    (own,) = (await get_user_profile(db_session, "emby-alice"))["top_series"]
    assert viewer["launches"] == own["plays"] == 3


async def test_versions_and_recreated_episodes_count_once(db_session, monkeypatch, alice):
    """Two copies of the series, and plays left on the ids of a third, dropped since."""
    await index(db_session, "show-2", tmdb_id=SERIES_ID, media_type="tv", title="Test Series 4K")
    serve_episodes(monkeypatch, {"show-1": FOUR, "show-2": [episode(1, 1, item="uhd-11"), episode(3, 1, item="uhd-31")]})
    await watch_episode(db_session, "alice", 1, 1)
    await watch_episode(db_session, "alice", 1, 1, item="uhd-11", series_name="Test Series 4K", days=1)
    await watch_episode(db_session, "alice", 1, 1, item="dropped", days=2)
    # The server took another spelling since: the id still says which series it is.
    await watch_episode(db_session, "alice", 3, 1, item="uhd-31", series_name="Old Spelling", days=3)

    viewer, available = await _alice(db_session)

    assert available == 5
    assert (viewer["episodes_seen"], viewer["progress"], viewer["completions"]) == (2, 40, 4)


async def test_an_episode_gone_from_the_library_no_longer_fills_the_bar(db_session, monkeypatch, alice):
    serve_episodes(monkeypatch, {"show-1": [episode(2, 1), episode(2, 2)]})
    await watch_episode(db_session, "alice", 1, 1)
    await watch_episode(db_session, "alice", 2, 1, days=1)

    viewer, available = await _alice(db_session)
    assert (viewer["episodes_seen"], available, viewer["progress"]) == (1, 2, 50)


async def test_episodes_without_a_number_are_told_apart_by_their_id(db_session, monkeypatch, alice):
    serve_episodes(monkeypatch, {"show-1": [episode(None, None, item="a"), episode(None, None, item="b")]})
    await watch_episode(db_session, "alice", None, None, item="a")

    viewer, available = await _alice(db_session)
    assert (viewer["episodes_seen"], available) == (1, 2)


@pytest.mark.parametrize("failure", [503, OSError("unreachable")])
async def test_a_silent_media_server_only_costs_the_total(db_session, monkeypatch, alice, failure):
    serve_episodes(monkeypatch, {"show-1": failure})
    await watch_episode(db_session, "alice", 1, 1)

    viewer, available = await _alice(db_session)
    assert (viewer["episodes_seen"], available, viewer["progress"]) == (1, None, None)


async def test_one_version_that_answers_is_enough(db_session, monkeypatch, alice):
    await index(db_session, "show-gone", tmdb_id=SERIES_ID, media_type="tv", title="Test Series")
    serve_episodes(monkeypatch, {"show-1": FOUR, "show-gone": 404})
    await watch_episode(db_session, "alice", 1, 1)

    assert (await _alice(db_session))[1] == 4


async def test_two_series_of_the_same_name_are_not_mixed(client, db_session, monkeypatch, alice):
    await index(db_session, "show-remake", tmdb_id=1, media_type="tv", title="Test Series")
    await make_portal_user(db_session, username="boss", role="admin")
    client.cookies.set(PORTAL_COOKIE, portal_token("boss"))
    serve_episodes(monkeypatch, {"show-1": FOUR})
    await watch_episode(db_session, "alice", 1, 1)
    await watch_episode(db_session, "alice", 1, 1, item="remake-11", days=1)

    assert (await client.get(SERIES_URL)).json()["viewers"][0]["launches"] == 1

    # Without the episodes nothing tells them apart: say so rather than mix them.
    serve_episodes(monkeypatch, {"show-1": 503})
    answer = await client.get(SERIES_URL)
    assert (answer.status_code, answer.json()) == (503, {"detail": "emby_unreachable"})


async def test_only_episodes_count(db_session, monkeypatch, alice):
    serve_episodes(monkeypatch, {"show-1": FOUR})
    await watch_episode(db_session, "alice", 1, 1)
    await play(db_session, "alice", item="teaser", item_type="Trailer", series_name="Test Series", days=2)
    await play(db_session, "alice", item="film-1", item_name="Test Series", days=1)

    assert (await _alice(db_session))[0]["launches"] == 1


async def test_no_connection_is_held_while_the_media_server_answers(db_session, monkeypatch, alice):
    client = serve_episodes(monkeypatch, {"show-1": FOUR})
    answer, held = client.get.side_effect, []

    async def get(url, **options):
        held.append(db_session.in_transaction())
        return await answer(url, **options)

    client.get.side_effect = get
    await watch_episode(db_session, "alice", 1, 1)
    await _alice(db_session)

    assert held == [False]
