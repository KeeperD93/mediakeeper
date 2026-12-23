"""Description of a playback, read from an Emby session: once, but for the tracks in use."""
from services.emby.streams import (
    language_heard,
    language_of_track,
    playing_audio,
    playing_subtitle,
)


def _stream(media_streams: list, kind: str) -> dict:
    return next((ms for ms in media_streams if ms.get("Type") == kind), {})


def _resolution(height: int) -> str | None:
    if height >= 2100:
        return "4K"
    if height >= 1000:
        return "1080p"
    if height >= 700:
        return "720p"
    return "SD" if height > 0 else None


def play_method(session: dict) -> str:
    play_state = session.get("PlayState", {})
    if session.get("TranscodingInfo", {}):
        return "Transcode"
    if play_state.get("PlayMethod") == "DirectStream":
        return "DirectStream"
    return play_state.get("PlayMethod") or "DirectPlay"


def genres(now_playing: dict) -> str | None:
    names = now_playing.get("Genres") or now_playing.get("GenreItems") or []
    if names and isinstance(names[0], dict):
        names = [g.get("Name", "") for g in names]
    return ",".join(g for g in names if g) or None


def tracks_in_use(session: dict) -> dict:
    """What is heard and read right now, which the player may change along the way."""
    return {
        "audio_codec": playing_audio(session).get("Codec", "").upper() or None,
        "audio_language": language_heard(session),
        "subtitle_language": language_of_track(playing_subtitle(session)),
    }


def session_metadata(session: dict) -> dict:
    """Columns of a new ``PlaybackSession`` that describe what is played and how."""
    now_playing = session.get("NowPlayingItem") or {}
    media_streams = now_playing.get("MediaStreams", [])
    video = _stream(media_streams, "Video")
    return {
        "user_name": session.get("UserName", ""),
        "item_name": now_playing.get("Name", ""),
        "item_type": now_playing.get("Type", ""),
        "series_name": now_playing.get("SeriesName"),
        "series_id": str(now_playing.get("SeriesId") or "") or None,
        "season_number": now_playing.get("ParentIndexNumber"),
        "episode_number": now_playing.get("IndexNumber"),
        "client_name": session.get("Client", ""),
        "device_name": session.get("DeviceName", ""),
        "ip_address": session.get("RemoteEndPoint", ""),
        "play_method": play_method(session),
        "container": now_playing.get("Container", ""),
        "video_codec": video.get("Codec", "").upper() or None,
        "resolution": _resolution(video.get("Height", 0)),
        "bitrate": now_playing.get("Bitrate") or video.get("BitRate"),
        "genres": genres(now_playing),
        "duration_ticks": now_playing.get("RunTimeTicks", 0),
        **tracks_in_use(session),
    }
