"""What the media server says of a play is recorded at the length of its columns."""
import pytest
from sqlalchemy import String, func, select

from models.base import OutsideText
from models.playback_stats import (
    PlaybackCompletion,
    PlaybackPauseEvent,
    PlaybackSession,
)
from tests._watch_measurement_helpers import STEP, T0, emby_session, poll, rows

PLAYS = (PlaybackSession, PlaybackPauseEvent, PlaybackCompletion)
# Identifiers, which are never cut, and what the application chooses itself.
OURS = {
    "session_key", "emby_session_key", "emby_session_id", "user_id", "item_id", "series_id", "library_id",
    "resolution", "source",
}
ENDLESS = "\x00\ud83d" + "X" * 900


def _endless(session: dict) -> dict:
    session |= {"UserName": ENDLESS, "Client": ENDLESS, "DeviceName": ENDLESS, "RemoteEndPoint": ENDLESS}
    session["PlayState"]["PlayMethod"] = ENDLESS
    session["NowPlayingItem"] |= {
        "Name": ENDLESS, "SeriesName": ENDLESS, "Genres": [ENDLESS], "Container": ENDLESS,
        "MediaStreams": [{"Index": n, "Type": kind, "Codec": ENDLESS, "Language": ENDLESS}
                         for n, kind in enumerate(("Video", "Audio", "Subtitle"))],
    }
    session["PlayState"]["SubtitleStreamIndex"] = 2
    return session


async def test_every_text_of_a_play_is_cut_to_its_column(db_session):
    """Alice's player gives endless names, all the way to the end of her film, and she pauses."""
    runtime, last = 600, 0
    for n in range(runtime // 5):
        at, last = T0 + n * STEP, 5 * (n + 1)
        alice = _endless(emby_session(at=at, position_s=last, runtime_s=runtime, user="ALICE", session="A"))
        bob = emby_session(at=at, position_s=last, user="BOB", session="B", item="OTHER")
        await poll(db_session, at, alice, bob, file_name=ENDLESS)
    at += STEP
    paused = _endless(emby_session(at=at, position_s=last, runtime_s=runtime, user="ALICE", session="A", paused=True))
    await poll(db_session, at, paused)

    assert {row.user_id: row.watched_seconds for row in await rows(db_session)} == {"ALICE": runtime, "BOB": runtime}
    for model in PLAYS:
        texts = [column for column in model.__table__.c if isinstance(column.type, OutsideText)]
        [kept] = (await db_session.execute(select(*texts).where(model.user_id == "ALICE"))).all()
        too_long = [column.name for column, text in zip(texts, kept, strict=True)
                    if text != "Films" and text != "Movie" and text != "X" * column.type.length]
        assert too_long == [], model.__name__


@pytest.mark.parametrize("model", PLAYS)
def test_a_new_text_is_cut_too(model):
    whole = {column.name for column in model.__table__.c if type(column.type) is String}
    assert whole <= OURS


async def test_what_a_query_looks_for_stays_whole(db_session):
    await poll(db_session, T0, _endless(emby_session(at=T0, position_s=5)))
    for sought, found in (("X" * 200, 1), ("X" * 201, 0)):
        count = select(func.count()).where(PlaybackSession.device_name == sought)
        assert await db_session.scalar(count) == found
