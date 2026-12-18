"""Pairing a recreated episode on the name of the file that was played.

A folder rename gives every title under it a new internal id, and the server
sometimes renumbers the special episodes while it identifies them again. The
numbers then point at the wrong episode, or at none; the file name does not
move, so the relink leans on it first and keeps the numbers as a fallback.
"""
import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from tests._stats_recreated_helpers import _client, _episode, _run

SPECIAL = "Test.Series.S00E62.mkv"
OTHER = "Test.Series.S00E99.mkv"
SERIES = ({"Id": "series-new", "Name": "Test Series"},)


def _live(item_id, season, number, file_name=None):
    """One episode as the server lists it now, with the file behind it."""
    item = {"Id": item_id, "ParentIndexNumber": season, "IndexNumber": number}
    if file_name:
        item["MediaSources"] = [{"Path": f"/media/Series/Test Series/Specials/{file_name}"}]
    return item


async def _item_ids(db) -> list[str]:
    return sorted((await db.execute(select(PlaybackSession.item_id))).scalars().all())


@pytest.mark.asyncio
async def test_a_renumbered_special_follows_its_file_and_not_its_number(db_session):
    """The measured case: the server moved the special from 62 to 4 and gave 62
    to another episode. The number alone would relink onto the wrong one."""
    db_session.add(_episode("k1", "old-62", 0, 62, file_name=SPECIAL))
    await db_session.commit()
    client = _client(
        alive=("new-special", "new-other", "series-new"),
        series=SERIES,
        episodes=(_live("new-special", 0, 4, SPECIAL), _live("new-other", 0, 62, OTHER)),
    )

    out = await _run(db_session, client, apply=True)

    assert (out["paired"], out["skipped"]) == (1, 0)
    assert await _item_ids(db_session) == ["new-special"]


@pytest.mark.asyncio
async def test_a_play_recorded_without_a_file_name_still_pairs_on_its_number(db_session):
    """Every play from before the collector kept the file name."""
    db_session.add(_episode("k1", "old-1", 1, 1))
    await db_session.commit()
    client = _client(
        alive=("new-1", "series-new"),
        series=SERIES,
        episodes=(_live("new-1", 1, 1, "Test.Series.S01E01.mkv"),),
    )

    out = await _run(db_session, client, apply=True)

    assert out["paired"] == 1
    assert await _item_ids(db_session) == ["new-1"]


@pytest.mark.asyncio
async def test_a_file_the_series_no_longer_lists_falls_back_to_the_number(db_session):
    """The file itself was renamed since: the numbers still answer."""
    db_session.add(_episode("k1", "old-1", 1, 1, file_name="Gone.From.The.Library.mkv"))
    await db_session.commit()
    client = _client(
        alive=("new-1", "series-new"),
        series=SERIES,
        episodes=(_live("new-1", 1, 1, "Test.Series.S01E01.mkv"),),
    )

    out = await _run(db_session, client, apply=True)

    assert out["paired"] == 1
    assert await _item_ids(db_session) == ["new-1"]


@pytest.mark.asyncio
async def test_two_episodes_sharing_a_file_name_are_never_paired(db_session):
    """Both are dropped, and with no number to fall back on nothing is written."""
    db_session.add(_episode("k1", "old-62", 0, 62, file_name=SPECIAL))
    await db_session.commit()
    client = _client(
        alive=("new-a", "new-b", "series-new"),
        series=SERIES,
        episodes=(_live("new-a", 0, 4, SPECIAL), _live("new-b", 0, 5, SPECIAL)),
    )

    out = await _run(db_session, client, apply=True)

    assert (out["paired"], out["skipped"]) == (0, 1)
    assert out["skipped_titles"][0]["reason"] == "episode_not_found"
    assert await _item_ids(db_session) == ["old-62"]


@pytest.mark.asyncio
async def test_a_title_played_before_and_after_stays_one_candidate(db_session):
    """One play kept the file name, an older one did not: one title, paired on it."""
    db_session.add(_episode("k1", "old-62", 0, 62))
    db_session.add(_episode("k2", "old-62", 0, 62, file_name=SPECIAL))
    await db_session.commit()
    client = _client(
        alive=("new-special", "series-new"),
        series=SERIES,
        episodes=(_live("new-special", 0, 4, SPECIAL),),
    )

    out = await _run(db_session, client, apply=True)

    assert (out["candidates"], out["paired"]) == (1, 1)
    assert await _item_ids(db_session) == ["new-special", "new-special"]


@pytest.mark.asyncio
async def test_the_episode_list_is_asked_for_the_path_of_each_file(db_session):
    db_session.add(_episode("k1", "old-1", 1, 1, file_name="Test.Series.S01E01.mkv"))
    await db_session.commit()
    client = _client(alive=("series-new",), series=SERIES, episodes=())

    await _run(db_session, client)

    episodes_call = next(
        call for call in client.get.await_args_list if "/Episodes" in call.args[0]
    )
    assert "Path" in episodes_call.kwargs["params"]["Fields"]
