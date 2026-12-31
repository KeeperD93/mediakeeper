"""The id of a recreated series, on the plays relinked: never on those of a namesake."""
from collections.abc import Iterable

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackCompletion, PlaybackSession
from tests._stats_recreated_helpers import _client, _episode, _run
from tests._watch_measurement_helpers import T0


def _play(
    key: str, item_id: str, season: int, number: int, series_id: str | None, **fields: str | None,
) -> PlaybackSession:
    play = _episode(key, item_id, season, number, **fields)
    play.series_id = series_id
    return play


async def _store(db, plays: list[PlaybackSession]) -> None:
    """The plays, each with the title it counts as watched."""
    db.add_all(plays)
    await db.flush()
    db.add_all([
        PlaybackCompletion(
            session_id=play.id, user_id="u1", user_name="User One", item_id=play.item_id, item_type="Episode",
            item_name=play.session_key, series_name=play.series_name, series_id=play.series_id,
            runtime_seconds=1400, watched_seconds=1400, completed_at=T0,
        ) for play in plays
    ])
    await db.commit()


def _recreated(numbers: Iterable[int], alive: Iterable[str] = ()):
    """« Test Series » as the server holds it now, under a new id, next to the ids ``alive``."""
    episodes = [{"Id": f"new-{n}", "ParentIndexNumber": 1, "IndexNumber": n} for n in numbers]
    return _client(
        alive=("series-new", *(episode["Id"] for episode in episodes), *alive),
        series=({"Id": "series-new", "Name": "Test Series"},), episodes=episodes, names={"series-new": "Test Series"},
    )


async def _series(db, model=PlaybackSession, key=PlaybackSession.session_key) -> dict:
    return dict((await db.execute(select(key, model.series_id))).all())


@pytest.mark.asyncio
async def test_only_the_series_recreated_takes_the_new_id(db_session):
    """Two series of one name: the first one left the server, the second was recreated."""
    await _store(db_session, [
        _play("gone", "gone-1", 5, 1, "series-gone"),
        _play("relinked", "old-1", 1, 1, "series-old"),
        _play("relinked-unknown", "old-2", 1, 2, None),
        _play("relinked-too", "old-3", 1, 3, "series-old", series_name="Test-Series"),
        _play("left-behind", "old-9", 1, 9, "series-old"),
        _play("in-doubt", "gone-2", 5, 2, None),
    ])

    out = await _run(db_session, _recreated((1, 2, 3)), apply=True)

    assert out["applied"] is True
    expected = {
        "gone": "series-gone", "relinked": "series-new", "relinked-unknown": "series-new",
        "relinked-too": "series-new", "left-behind": "series-new", "in-doubt": None,
    }
    assert await _series(db_session) == expected
    assert await _series(db_session, PlaybackCompletion, PlaybackCompletion.item_name) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("played", [2, 8])
async def test_one_episode_alike_does_not_carry_the_namesake_off(db_session, played):
    """The first series left the server, the second was recreated: their third episodes bear one title."""
    def title(series: str, number: int) -> str:
        return "Test Wedding" if number == 3 else f"{series} story {number}"

    numbers = range(3, 3 + played)
    await _store(db_session, [
        *(_play(f"gone-{n}", f"gone-{n}", 1, n, "series-gone", title=title("First", n)) for n in numbers),
        *(_play(f"old-{n}", f"old-{n}", 1, n, "series-old", title=title("Second", n)) for n in range(1, 13)),
    ])
    server = _client(
        alive=("series-new",), series=({"Id": "series-new", "Name": "Test Series"},), names={"series-new": "Test Series"},
        episodes=[
            {"Id": f"new-{n}", "ParentIndexNumber": 1, "IndexNumber": n, "Name": title("Second", n)} for n in range(1, 13)
        ],
    )

    out = await _run(db_session, server, apply=True)

    assert out["applied"] is True
    # Of two episodes, half is enough to be taken for the other series: that one goes, alone.
    expected = {f"gone-{n}": "series-new" if (n, played) == (3, 2) else "series-gone" for n in numbers}
    expected |= {f"old-{n}": "series-new" for n in range(1, 13)}
    assert await _series(db_session) == expected
    assert await _series(db_session, PlaybackCompletion, PlaybackCompletion.item_name) == expected


@pytest.mark.asyncio
async def test_the_rest_of_a_series_follows_once_most_of_it_is_back(db_session):
    """A scan of the media server can bring a folder back in several times."""
    await _store(db_session, [_play(f"play-{n}", f"old-{n}", 1, n, "series-old") for n in range(1, 6)])

    await _run(db_session, _recreated((1, 2)), apply=True)
    assert await _series(db_session) == {f"play-{n}": "series-new" if n <= 2 else "series-old" for n in range(1, 6)}

    await _run(db_session, _recreated((1, 2, 3, 4)), apply=True)
    assert set((await _series(db_session)).values()) == {"series-new"}


@pytest.mark.asyncio
@pytest.mark.parametrize(("former", "followed"), [(2, True), (3, False)])
@pytest.mark.parametrize("alive", [(), ("old-1",)], ids=["", "an id given to another title since"])
async def test_the_plays_under_a_former_name_follow_the_id_of_their_series(db_session, former, followed, alive):
    """The media server corrected the name between two evenings, then recreated the series. Its id tells
    what the name no longer does, once most of all that bore it is back."""
    names = {n: "Former Series" if n <= former else "Test Series" for n in range(1, 6)}
    await _store(db_session, [
        *(_play(f"play-{n}", f"old-{n}", 1, n, "series-old", series_name=name) for n, name in names.items()),
        _play("namesake", "other-1", 1, 1, "series-other", series_name="Former Series"),
    ])

    out = await _run(db_session, _recreated(range(1, 6), alive), apply=True)

    assert out["paired"] == 5 - former
    expected = {f"play-{n}": "series-new" if followed or n > former else "series-old" for n in names}
    expected["namesake"] = "series-other"
    assert await _series(db_session) == expected
    assert await _series(db_session, PlaybackCompletion, PlaybackCompletion.item_name) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("former", [{1, 2}, {4, 5}])
async def test_a_series_that_took_the_former_name_keeps_to_its_own(db_session, former):
    """Both recreated at once: one name leads to one series, and one id to the other."""
    await _store(db_session, [
        *(
            _play(f"play-{n}", f"old-{n}", 1, n, "series-old", series_name="Former Series" if n in former else "Test Series")
            for n in range(1, 6)
        ),
        *(
            _play(f"other-{n}", f"other-{n}", 1, n, "series-other", series_name="Former Series", title=f"Another story {n}")
            for n in range(1, 4)
        ),
    ])
    held = {"series-new": ("Test Series", "Test Story"), "series-took": ("Former Series", "Another story")}

    out = await _run(db_session, _client(
        alive=tuple(held), names={series_id: name for series_id, (name, _) in held.items()},
        series=[{"Id": series_id, "Name": name} for series_id, (name, _) in held.items()],
        episodes={series_id: [
            {"Id": f"{series_id}-{n}", "ParentIndexNumber": 1, "IndexNumber": n, "Name": f"{title} {n}"} for n in range(1, 6)
        ] for series_id, (_, title) in held.items()},
    ), apply=True)

    assert out["paired"] == 6
    assert await _series(db_session) == {
        **{f"play-{n}": "series-new" for n in range(1, 6)}, **{f"other-{n}": "series-took" for n in range(1, 4)},
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(("others", "story"), [(1, "Another story"), (9, "Another story"), (1, "Episode")])
@pytest.mark.parametrize("still_there", [True, False])
async def test_another_series_that_had_the_same_id_keeps_its_plays(db_session, others, story, still_there):
    """A server installed again counts its ids from one: « 500 » was a series, then another."""
    await _store(db_session, [
        *(_play(f"play-{n}", f"old-{n}", 1, n, "500") for n in range(1, 11)),
        *(
            _play(f"other-{n}", f"other-{n}", 1, n, "500", series_name="Another Series", title=f"{story} {n}")
            for n in range(1, others + 1)
        ),
    ])
    held = ("500", *(f"other-{n}" for n in range(1, others + 1))) if still_there else ()

    out = await _run(db_session, _recreated(range(1, 7), alive=held), apply=True)

    assert out["paired"] == 6
    # Nor does it hold back those the first series left behind.
    expected = {f"play-{n}": "series-new" for n in range(1, 11)} | {f"other-{n}": "500" for n in range(1, others + 1)}
    assert await _series(db_session) == expected
    assert await _series(db_session, PlaybackCompletion, PlaybackCompletion.item_name) == expected
