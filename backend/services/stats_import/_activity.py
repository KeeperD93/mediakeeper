"""Import of jf_playback_activity entries (Jellystats playbacks)."""
import logging
import re
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import assume_utc
from models.playback_stats import PlaybackSession
from services.portal.gdpr_erased import is_erased
from services.stats_collector import history_measure

from ._already_here import HoursRecorded, breathe

logger = logging.getLogger("mediakeeper.stats.import")

LONGEST = 86400  # 24 h, in seconds


def activity_key(entry: dict) -> str:
    return f"js_{entry.get('Id') or ''}"


def _parse_se(item_name: str) -> tuple[int | None, int | None, str]:
    """Extract (season, episode, episode_title) from 'Series - S01E06 - Title'."""
    se_match = re.search(r'S(\d+)E(\d+)', item_name, re.IGNORECASE)
    season_number: int | None = None
    episode_number: int | None = None
    if se_match:
        season_number = int(se_match.group(1))
        episode_number = int(se_match.group(2))
        parts = item_name.split(' - ')
        if len(parts) >= 3:
            item_name = parts[-1].strip()
        elif len(parts) == 2:
            item_name = parts[-1].strip()
    return season_number, episode_number, item_name


def _parse_date(date_str: str, fallback: datetime) -> datetime:
    if not date_str:
        return fallback
    try:
        return assume_utc(datetime.fromisoformat(date_str.replace("Z", "+00:00")))
    except Exception:
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(date_str, fmt).replace(tzinfo=timezone.utc)
            except Exception:  # noqa: S112 -- intentional best-effort iteration, skip individual failure
                continue
    return fallback


def is_copied(entry: dict) -> bool:
    """Taken by the other tool from its second list, under the number the play has there."""
    return bool(entry.get("imported")) or str(entry.get("Id")).isdigit()


def _played(entry: dict, now: datetime) -> tuple[datetime, datetime, int]:
    """When it started and ended, and its seconds as they are told. The date is the moment the player
    was closed; that of a copied play, its start."""
    date = entry.get("ActivityDateInserted") or entry.get("DateCreated") or entry.get("Date") or entry.get("date") or ""
    seconds = max(int(entry.get("PlaybackDuration") or 0), 0)
    start = _parse_date(date, now)
    if not is_copied(entry):
        start -= timedelta(seconds=seconds)
    return start, start + timedelta(seconds=min(seconds, LONGEST)), seconds


def first_hand_plays(jf_activity: list, now: datetime) -> Iterator[tuple[datetime, datetime]]:
    """When the plays the other tool saw itself started and ended."""
    for entry in jf_activity:
        try:
            if not is_copied(entry):
                yield _played(entry, now)[:2]
        except (ValueError, TypeError, OverflowError):  # told unreadable by the import itself
            continue


def _item_type(series_name: str | None, streams: list) -> str:
    """The list does not say it: what has no picture is music."""
    if series_name:
        return "Episode"
    return "Movie" if not streams or any(s.get("Type") == "Video" for s in streams) else "Audio"


async def _import_playback_activity(
    db: AsyncSession,
    jf_activity: list,
    existing_keys: set[str],
    recorded: HoursRecorded,
    or_first_hand: HoursRecorded,
    erased: frozenset[str],
    item_to_library: dict,
    report: dict,
    now: datetime,
) -> None:
    """Iterate over jf_playback_activity and create the matching PlaybackSession rows."""
    logger.info("Jellystats import: %s playback entries to process", len(jf_activity))

    if jf_activity:
        sample = jf_activity[0]
        date_fields = [k for k in sample.keys() if any(d in k.lower() for d in ("date", "time", "created", "insert"))]
        logger.info("[import] Date fields detected in jf_playback_activity: %s", date_fields)
        logger.info("[import] Example: %s", {k: sample.get(k) for k in date_fields})

    batch: list[PlaybackSession] = []

    for count, entry in enumerate(jf_activity):
        await breathe(count)
        try:
            if not entry.get("Id"):
                report["playback_errors"] += 1
                continue

            session_key = activity_key(entry)
            if session_key in existing_keys:
                report["playback_skipped"] += 1
                continue

            if is_erased(erased, entry.get("UserId"), None):
                continue  # not a duplicate: the report counts those

            started_at, ended_at, duration_sec = _played(entry, now)
            if (or_first_hand if is_copied(entry) else recorded).around(started_at, ended_at):
                report["playback_skipped"] += 1
                continue

            series_name = entry.get("SeriesName")
            # Null on a copied play.
            streams = entry.get("MediaStreams") or []
            item_type = _item_type(series_name, streams)

            season_number = None
            episode_number = None
            item_name = entry.get("NowPlayingItemName") or ""
            if series_name and item_name:
                season_number, episode_number, item_name = _parse_se(item_name)

            video_stream = next((s for s in streams if s.get("Type") == "Video"), {})
            audio_stream = next((s for s in streams if s.get("Type") == "Audio" and s.get("IsDefault")), None)
            if not audio_stream:
                audio_stream = next((s for s in streams if s.get("Type") == "Audio"), {})

            height = video_stream.get("Height") or 0
            resolution = (
                "4K" if height >= 2100 else
                "1080p" if height >= 1000 else
                "720p" if height >= 700 else
                "SD" if height > 0 else None
            )

            play_method = entry.get("PlayMethod", "DirectPlay")
            if entry.get("TranscodingInfo"):
                play_method = "Transcode"

            position_ticks = duration_sec * 10_000_000
            duration_sec = min(duration_sec, LONGEST)

            item_id_str = entry.get("NowPlayingItemId") or ""
            episode_id_str = entry.get("EpisodeId") or ""
            library_name = item_to_library.get(episode_id_str) or item_to_library.get(item_id_str)
            if not library_name:
                if item_type == "Episode":
                    library_name = "Séries"
                else:
                    library_name = "Films" if item_type == "Movie" else "Musique"

            row = PlaybackSession(
                session_key=session_key,
                user_id=entry.get("UserId") or "",
                user_name=entry.get("UserName") or "",
                item_id=item_id_str,
                item_name=item_name,
                item_type=item_type,
                series_name=series_name,
                season_number=season_number,
                episode_number=episode_number,
                library_name=library_name,
                client_name=entry.get("Client", ""),
                device_name=entry.get("DeviceName", ""),
                ip_address=entry.get("RemoteEndPoint", ""),
                play_method=play_method,
                container=entry.get("OriginalContainer", ""),
                video_codec=(video_stream.get("Codec") or "").upper() or None,
                audio_codec=(audio_stream.get("Codec") or "").upper() or None,
                resolution=resolution,
                bitrate=video_stream.get("BitRate"),
                duration_ticks=0,
                position_ticks=position_ticks,
                started_at=started_at,
                last_seen_at=ended_at,
                ended_at=ended_at,
                is_active=False,
                **history_measure(session_key, item_type, started_at, duration_sec),
            )
            batch.append(row)
            existing_keys.add(session_key)
            report["playback_imported"] += 1

            if len(batch) >= 500:
                db.add_all(batch)
                await db.flush()
                batch = []

        except Exception as e:
            logger.warning("Error importing Jellystats entry: %s", e)
            report["playback_errors"] += 1

    if batch:
        db.add_all(batch)
