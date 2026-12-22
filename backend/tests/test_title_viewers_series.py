"""Who watched a series: finished episodes among those the library holds, versions together."""
import pytest

from core.errors import CodedError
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
    serve_episodes(monkeypatch, {
        "show-1": FOUR, "show-2": [episode(1, 1, item="uhd-11"), episode(3, 1, item="uhd-31", runtime=6000)],
    })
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


@pytest.mark.parametrize("answer", [503, OSError("unreachable")])
async def test_nobody_is_named_while_the_media_server_is_silent(client, db_session, monkeypatch, alice, answer):
    """The history keeps no id of the series: its name alone could be that of another."""
    await make_portal_user(db_session, username="boss", role="admin")
    client.cookies.set(PORTAL_COOKIE, portal_token("boss"))
    serve_episodes(monkeypatch, {"show-1": answer})
    await watch_episode(db_session, "alice", 1, 1)

    refused = await client.get(SERIES_URL)
    assert (refused.status_code, refused.json()) == (503, {"detail": "emby_unreachable"})


@pytest.mark.parametrize("answer", [[], [episode(1, 1, missing=True)], 404])
async def test_a_series_left_without_an_episode_is_no_failure(db_session, monkeypatch, alice, answer):
    """Asking again would never change the answer."""
    serve_episodes(monkeypatch, {"show-1": answer})
    await watch_episode(db_session, "alice", 1, 1, item="gone")

    assert await get_title_viewers(db_session, "tv", SERIES_ID, "fr") == {"viewers": [], "episodes_available": 0}

    # Unless another version does not say what it holds.
    await index(db_session, "show-2", tmdb_id=SERIES_ID, media_type="tv", title="Test Series")
    serve_episodes(monkeypatch, {"show-1": answer, "show-2": 503})
    with pytest.raises(CodedError, match="emby_unreachable"):
        await get_title_viewers(db_session, "tv", SERIES_ID, "fr")


@pytest.mark.parametrize("other", [404, 503])
async def test_one_version_that_answers_is_enough(db_session, monkeypatch, alice, other):
    await index(db_session, "show-gone", tmdb_id=SERIES_ID, media_type="tv", title="Test Series")
    serve_episodes(monkeypatch, {"show-1": FOUR, "show-gone": other})
    await watch_episode(db_session, "alice", 1, 1)

    assert (await _alice(db_session))[1] == 4


async def test_two_series_of_the_same_name_are_not_mixed(db_session, monkeypatch, alice):
    await index(db_session, "show-remake", tmdb_id=1, media_type="tv", title="Test Series")
    serve_episodes(monkeypatch, {"show-1": FOUR})
    await watch_episode(db_session, "alice", 1, 1)
    await watch_episode(db_session, "alice", 1, 1, item="remake-11", days=1)

    assert (await _alice(db_session))[0]["launches"] == 1


async def test_an_import_kept_under_the_id_of_the_series_is_not_lost_to_a_namesake(db_session, monkeypatch, alice):
    await index(db_session, "show-remake", tmdb_id=1, media_type="tv", title="Test Series")
    serve_episodes(monkeypatch, {"show-1": FOUR})
    await watch_episode(db_session, "alice", 1, 1, item="show-1", imported=True)

    viewer, available = await _alice(db_session)
    assert (viewer["launches"], viewer["imported"], available) == (1, 1, 4)
    # None finished as far as anyone knows, which is not « none ».
    assert (viewer["episodes_seen"], viewer["progress"]) == (None, None)

    await watch_episode(db_session, "alice", 1, 2, days=1)
    viewer, _ = await _alice(db_session)
    assert (viewer["episodes_seen"], viewer["progress"], viewer["imported"]) == (1, 25, 1)


async def test_a_renumbered_episode_counts_under_its_new_number(db_session, monkeypatch, alice):
    serve_episodes(monkeypatch, {"show-1": [episode(2, 1, item="ep-1"), episode(2, 2, item="ep-2")]})
    for days, (number, item) in enumerate([(25, "ep-1"), (26, "ep-2")]):
        await watch_episode(db_session, "alice", 1, number, item=item, days=days)

    viewer, available = await _alice(db_session)
    assert (viewer["episodes_seen"], available, viewer["progress"]) == (2, 2, 100)


async def _viewers(db) -> list[tuple[str, int]]:
    answer = await get_title_viewers(db, "tv", SERIES_ID, "fr")
    return [(viewer["display_name"], viewer["launches"]) for viewer in answer["viewers"]]


async def test_an_episode_id_given_to_another_series_shows_nobody(db_session, monkeypatch, alice):
    """Same number on top of it: its title or its runtime tells, or else nothing does."""
    await watch_episode(db_session, "alice", 1, 1, item="777", series_name="Other Series", item_name="Episode 1")
    for runtime in (5000, 6090, None):
        serve_episodes(monkeypatch, {"show-1": [episode(1, 1, item="777", runtime=runtime, title="Episode 1")]})
        assert await _viewers(db_session) == []
    # As long to the second, but another number.
    serve_episodes(monkeypatch, {"show-1": [episode(1, 2, item="777", runtime=6000), episode(1, 3)]})
    assert await _viewers(db_session) == []

    # Nor does it add to what she did watch of this one.
    await watch_episode(db_session, "alice", 1, 3, days=1)
    assert await _viewers(db_session) == [("alice", 1)]


@pytest.mark.parametrize(("title", "runtimes"), [
    # Another story under each number, however long.
    ("Another Story", [6000] * 8),
    ("Another Story", [None] * 8),
    # No title to compare: a runtime near the other, or all alike, proves nothing.
    ("Episode 1", [None] * 8),
    ("Episode 1", [6010] * 8),
    ("Episode 1", [6000] * 8),
])
async def test_a_series_gone_from_the_library_does_not_name_its_viewers_on_a_remake(
    db_session, monkeypatch, alice, title, runtimes,
):
    for number in range(1, 9):
        await watch_episode(db_session, "alice", 1, number, item=f"old-{number}", days=number)
    serve_episodes(monkeypatch, {
        "show-1": [episode(1, number, runtime=runtime, title=title) for number, runtime in enumerate(runtimes, 1)],
    })

    assert await _viewers(db_session) == []


async def test_what_she_watched_of_the_series_it_replaced_is_not_added_to_a_remake(db_session, monkeypatch, alice):
    serve_episodes(monkeypatch, {"show-1": [episode(1, 1), episode(1, 2, title="Another Story")]})
    await watch_episode(db_session, "alice", 1, 1)
    await watch_episode(db_session, "alice", 1, 2, item="old-2", days=1)
    await watch_episode(db_session, "alice", 7, 1, item="old-7", days=2)  # a season the remake does not have

    assert await _viewers(db_session) == [("alice", 1)]


async def test_one_episode_that_differs_takes_nobody_else_away(db_session, monkeypatch, alice):
    """The season was replaced, and the library calls its last episode by another name."""
    for name in ("bob", "carol"):
        await make_portal_user(db_session, username=name)
    for number in range(1, 13):
        await watch_episode(db_session, "alice", 1, number, item=f"old-{number}", days=number)
        if number < 12:
            await watch_episode(db_session, "bob", 1, number, item=f"old-{number}", days=20 + number)
    await watch_episode(db_session, "carol", 1, 12, item="old-12", days=40)
    serve_episodes(monkeypatch, {"show-1": [
        episode(1, number, item=f"new-{number}", runtime=5000, title="Another Story" if number == 12 else None)
        for number in range(1, 13)
    ]})

    assert await _viewers(db_session) == [("bob", 11), ("alice", 11)]


async def test_a_series_renamed_since_is_known_by_its_episodes(db_session, monkeypatch, alice):
    """Another language, files replaced under the ids they had, and one renumbered."""
    serve_episodes(monkeypatch, {"show-1": [episode(1, number, runtime=5000) for number in (1, 2)]})
    for number in (1, 2):
        await watch_episode(db_session, "alice", 1, number, series_name="Série de test", days=number)
    await watch_episode(
        db_session, "alice", 0, 9, item="s1e2", item_name="Test Story 1-2", series_name="Série de test", days=3,
    )

    assert await _viewers(db_session) == [("alice", 3)]


async def test_every_version_of_an_episode_can_tell_it(db_session, monkeypatch, alice):
    await index(db_session, "show-2", tmdb_id=SERIES_ID, media_type="tv", title="Test Series 4K")
    serve_episodes(monkeypatch, {
        "show-1": [episode(1, 1, item="hd", title="Another Story")], "show-2": [episode(1, 1, item="uhd")],
    })
    await watch_episode(db_session, "alice", 1, 1, item="old-1")

    assert await _viewers(db_session) == [("alice", 1)]


async def test_a_season_removed_since_counts_for_whoever_is_known_otherwise(db_session, monkeypatch, alice):
    serve_episodes(monkeypatch, {"show-1": [episode(4, 1)]})
    await watch_episode(db_session, "alice", 1, 1, item="gone-1")
    assert await _viewers(db_session) == []

    # Known by the id, then by an episode of the series recreated.
    for days, item in ((1, None), (2, "old-41")):
        await watch_episode(db_session, "alice", 4, 1, item=item, days=days)
        assert await _viewers(db_session) == [("alice", days + 1)]

    await make_portal_user(db_session, username="bob")
    await watch_episode(db_session, "bob", 1, 1, item="gone-1", days=3)
    assert await _viewers(db_session) == [("alice", 3)]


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
