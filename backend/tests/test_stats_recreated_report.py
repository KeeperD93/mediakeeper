"""What the relink says of itself: a line for each title, with how many of its episodes, whatever the list is cut to."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from constants import stats_repair
from tests._recreated_series_helpers import (
    held,
    histoire,
    of_a_file,
    plays_of,
    read,
    relink,
    server_of,
    shelve,
    shelve_films,
    story,
    untitled,
)
from tests._stats_recreated_helpers import _movie, _run

pytestmark = pytest.mark.asyncio
_LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"


async def test_the_episodes_of_a_series_are_one_line(db_session):
    out = await relink(db_session, plays_of("old", range(1, 14)))
    assert out["skipped_titles"] == [{"title": "Test Series", "reason": "series_not_found", "kind": "episode", "count": 13}]
    assert (out["skipped"], out["candidates"], len(out["unanswered"])) == (13, 13, 0)


async def test_two_spellings_are_one_line_and_two_reasons_are_two(db_session):
    plays = [*plays_of("old", (1, 2), title=story), *plays_of("spelt", (3, 4), name="Test-Series", title=histoire), *plays_of("gone", (9,), title=story)]
    out = await relink(db_session, plays, held("new", range(1, 5), title=story))
    assert out["paired"] == 2
    assert sorted((line["reason"], line["count"]) for line in out["skipped_titles"]) == [("episode_not_found", 1), ("title_uncertain", 2)]


async def test_an_import_counts_its_episodes(db_session):
    """They all bear the id of the series."""
    plays = plays_of("old", range(1, 6))
    for play in plays:
        play.session_key, play.item_id = f"js_{play.episode_number}", "series-old"
    assert (await relink(db_session, plays))["skipped"] == 5


async def test_an_episode_known_by_two_ids_counts_once(db_session):
    plays = [*plays_of("first", (1, 2), series_id="first", title=story), *plays_of("second", (1, 2), series_id="second", title=story)]
    db_session.add_all(plays)
    await db_session.commit()
    assert (await _run(db_session, server_of()))["skipped"] == 2
    assert (await _run(db_session, server_of(held("new", (1, 2), title=story))))["paired"] == 2


@pytest.mark.parametrize(("other", "count"), [
    ({"title": histoire, "seconds": lambda n: of_a_file(n) + 90}, 16), ({"title": untitled, "seconds": lambda n: of_a_file(n) + 90}, 16),
    ({"title": histoire, "seconds": of_a_file}, 8), ({"title": untitled, "seconds": lambda n: 0}, 8),
], ids=["other titles", "other lengths", "the same files in another language", "nothing tells"])
async def test_two_series_of_one_name_left_aside_count_for_two(db_session, other, count):
    """Each holds an episode of its own at the same place."""
    plays = [*plays_of("one", range(1, 9), series_id="one", title=story, seconds=of_a_file), *plays_of("two", range(1, 9), series_id="two", **other)]
    out = await relink(db_session, plays)
    assert [line["count"] for line in out["skipped_titles"]] == [count]
    assert out["skipped"] == count


async def test_a_film_is_not_in_the_line_of_a_series_of_its_name(db_session):
    """Both are uncertain: the server holds another film and another series of that name."""
    film = {"Id": "film-new", "Name": "Test Series", "ProductionYear": 2021, "RunTimeTicks": 1}
    db_session.add_all([*plays_of("old", (1, 2), title=story), *plays_of("spelt", (3,), name="Test-Series", title=story), _movie("film", "film-old", name="Test Series")])
    await db_session.commit()
    server = server_of(held("new", range(1, 4), title=histoire, seconds=of_a_file))
    answer = server.get.side_effect

    async def get(url, params=None, headers=None):
        if (params or {}).get("IncludeItemTypes") == "Movie":
            return SimpleNamespace(status_code=200, json=lambda: {"Items": [film]})
        return await answer(url, params=params, headers=headers)

    server.get.side_effect = get
    out = await _run(db_session, server)
    assert sorted((line["title"], line["reason"], line["kind"], line["count"]) for line in out["skipped_titles"]) == [
        ("Test Series", "title_uncertain", "episode", 3), ("Test Series", "title_uncertain", "movie", 1),
    ]


async def test_what_would_be_relinked_is_shown_with_its_name_of_today(db_session):
    """A series, and a film whose file is the one played."""
    library = held("new", range(1, 7), name="La Série d'essai", title=histoire, seconds=of_a_file)
    film = {"Id": "film-new", "Name": "Le Film d'essai", "OriginalTitle": "Test Movie", "RunTimeTicks": 60_000_000_001}
    db_session.add_all([*plays_of("old", range(1, 7), title=story, seconds=of_a_file), _movie("film", "film-old", runtime=60_000_000_001)])
    await db_session.commit()
    await shelve(db_session, library)
    await shelve_films(db_session, film)
    await read(db_session)

    server = server_of(library)
    answer = server.get.side_effect

    async def get(url, params=None, headers=None):
        if (params or {}).get("IncludeItemTypes") == "Movie":
            return SimpleNamespace(status_code=200, json=lambda: {"Items": [film]})
        return await answer(url, params=params, headers=headers)

    server.get.side_effect = get
    out = await _run(db_session, server, collect_details=True)
    assert out["paired"] == 7
    assert out["details"] == [
        {"title": "Test Movie", "to": "Le Film d'essai", "kind": "movie", "count": 1},
        {"title": "Test Series", "to": "La Série d'essai", "kind": "episode", "count": 6},
    ]


@pytest.mark.parametrize("are_back", [False, True])
async def test_the_list_is_cut_after_it_is_grouped_and_the_counts_tell_of_all(db_session, are_back):
    plays = [play for n in range(60) for play in plays_of(f"old{n}", range(1, 4), name=f"Test {n:02}", title=story)]
    db_session.add_all(plays)
    await db_session.commit()
    library = [held(f"new{n}", range(1, 4), name=f"Test-{n:02}", title=story) for n in range(60)] if are_back else []
    out = await _run(db_session, server_of(*library), collect_details=True)

    lines, count = (out["details"], out["paired"]) if are_back else (out["skipped_titles"], out["skipped"])
    assert (len(lines), count) == (50, 180)
    assert [(line["title"], line["count"]) for line in lines[:2]] == [("Test 00", 3), ("Test 01", 3)]


@pytest.mark.parametrize("locale", ["fr", "en"])
async def test_every_reason_and_kind_has_its_words(locale):
    words = json.loads((_LOCALES / f"{locale}.json").read_text(encoding="utf-8"))["stats"]["recreated"]
    reasons = {getattr(stats_repair, name) for name in stats_repair.__all__ if not name.startswith("BY_")}
    assert set(words["reasons"]) == reasons
    assert set(words["kinds"]) == {"episode", "movie", "other"}
