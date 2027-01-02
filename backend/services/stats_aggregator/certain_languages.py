"""Tell the plays of an older version that were heard for certain in the language they bear.

Those versions noted the language of the first track of the file, heard or not. When the file
holds no other there is no doubt, and the trophies on languages keep such a play.

The server only describes the file it holds today: the play has to be of that very one. Whatever
is in doubt is not certain, and each title is asked about once, gone from the server included. Only
what the server did not answer for is asked again, with the next library pass, or a day later for
a title it chokes on; ``recreated`` asks again about the plays it moves onto the new id of their title.
"""
import logging

from sqlalchemy import Row, and_, bindparam, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import WATCH_ITEM_TYPES
from core.database import release_connection
from models.playback_stats import PlaybackSession
from services.emby import _get_emby_config
from services.emby.streams import (
    codec_of,
    language_of_track,
    resolution_of,
    tracks_of,
)
from services.portal.iso_lang_map import language_of

from ._media_server import MediaServer

logger = logging.getLogger("mediakeeper.stats.aggregator")

# Titles in one call: describing the files of each takes the server far longer than naming it.
BATCH_SIZE = 25
# A list of titles can leave out the other versions of each, unless they are asked for by name.
_VERSIONS = "MediaSources,AlternateMediaSources"
_UNSETTLED = and_(
    PlaybackSession.language_certain.is_(None),
    PlaybackSession.file_name.is_(None),
    PlaybackSession.audio_language.is_not(None),  # an imported play bears none
    PlaybackSession.item_type.in_(WATCH_ITEM_TYPES),
    PlaybackSession.item_id != "",
    PlaybackSession.is_active.is_not(True),
)
# Not on a play moved onto another id since it was read: the answer was about the former one.
_WRITE = (
    update(PlaybackSession)
    .where(
        PlaybackSession.id == bindparam("play"), PlaybackSession.item_id == bindparam("title"),
        PlaybackSession.language_certain.is_(None),
    )
    .values(language_certain=bindparam("certain"))
)


def _is_certain(play: Row, title: dict) -> bool:
    """Whether the title is one file, which speaks the language noted and no other, and is still
    the one played: a track taken out of it, or another file in its place, changes the bitrate.

    Several versions are a doubt: nothing kept which of them was played."""
    versions = title.get("MediaSources") or []
    if len(versions) != 1:
        return False
    [file] = versions
    video, audio = next(iter(tracks_of(file, "Video")), {}), tracks_of(file, "Audio")
    spoken = {language_of(language_of_track(track)) for track in audio}
    return (
        None not in spoken and spoken == {language_of(play.audio_language)}
        and bool(play.duration_ticks and play.bitrate)
        and (play.duration_ticks, play.bitrate) == (file.get("RunTimeTicks"), file.get("Bitrate"))
        # Its first tracks, as an older version noted them, by the height of the picture alone: another version may
        # have played, gone since.
        and (play.resolution, play.video_codec, play.audio_codec)
        == (resolution_of({"Height": video.get("Height")}), codec_of(video), codec_of(audio[0]))
    )


async def _settle(db: AsyncSession, titles: dict[str, dict]) -> list[bool]:
    """The plays are read after the answer: judged on what they are by now."""
    plays = (await db.execute(
        select(
            PlaybackSession.id, PlaybackSession.item_id, PlaybackSession.audio_language,
            PlaybackSession.duration_ticks, PlaybackSession.bitrate,
            PlaybackSession.resolution, PlaybackSession.video_codec, PlaybackSession.audio_codec,
        ).where(_UNSETTLED, PlaybackSession.item_id.in_(titles)).order_by(PlaybackSession.id)
    )).all()
    verdicts = [
        {"play": play.id, "title": play.item_id, "certain": _is_certain(play, titles[play.item_id])} for play in plays
    ]
    if verdicts:
        # On the connection: a session takes such a list for rows named by their primary key alone.
        await (await db.connection()).execute(_WRITE, verdicts)
    await db.commit()
    return [verdict["certain"] for verdict in verdicts]


async def count_languages_to_settle(db: AsyncSession) -> int:
    """How many titles the media server is still to be asked about."""
    return await db.scalar(select(func.count(PlaybackSession.item_id.distinct())).where(_UNSETTLED)) or 0


async def settle_certain_languages(db: AsyncSession) -> dict:
    """Ask about every title that has a play in doubt. Counts titles, then plays."""
    if not (config := await _get_emby_config(db)):
        return {"error": "no_active_media_source"}
    item_ids = list((await db.execute(
        select(PlaybackSession.item_id).where(_UNSETTLED).distinct().order_by(PlaybackSession.item_id)
    )).scalars())
    # The answers can take minutes: they are awaited without a connection of the pool.
    await release_connection(db)
    server = MediaServer(*config, "CERTAIN_LANGUAGES")
    answered, verdicts, holds_some = 0, [], False
    for start in range(0, len(item_ids), BATCH_SIZE):
        titles = await server.titles(item_ids[start:start + BATCH_SIZE], _VERSIONS)
        # An empty server, new or not restored yet, does not say that these are gone for good.
        holds_some = holds_some or any(titles.values())
        if titles and not holds_some and not (holds_some := bool(await server.any_title())):
            break
        if titles:
            answered += len(titles)
            verdicts += await _settle(db, titles)
    result = {
        "titles": len(item_ids), "answered": answered, "certain": sum(verdicts),
        "in_doubt": len(verdicts) - sum(verdicts), "calls": server.calls,
    }
    if server.calls:
        logger.info(
            "[CERTAIN_LANGUAGES] %s of %s titles answered for in %s calls: %s plays certain, %s in doubt",
            result["answered"], result["titles"], result["calls"], result["certain"], result["in_doubt"],
        )
    return result
