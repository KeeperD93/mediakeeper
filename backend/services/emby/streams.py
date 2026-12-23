"""Which tracks of a file an Emby session is playing, among all those the file holds."""
from models.playback_stats import LANGUAGE_LENGTH


def _tracks(session: dict, kind: str) -> list[dict]:
    streams = (session.get("NowPlayingItem") or {}).get("MediaStreams") or []
    return [stream for stream in streams if stream.get("Type") == kind]


def _in_use(session: dict, kind: str) -> dict | None:
    """The track the player names, by its index in the file."""
    index = (session.get("PlayState") or {}).get(f"{kind}StreamIndex")
    return next((track for track in _tracks(session, kind) if index is not None and track.get("Index") == index), None)


def playing_audio(session: dict) -> dict:
    """The audio track being heard. A player that names none plays the default one of the file."""
    tracks = _tracks(session, "Audio")
    return (
        _in_use(session, "Audio")
        or next((track for track in tracks if track.get("IsDefault")), None)
        or next(iter(tracks), {})
    )


def language_heard(session: dict) -> str | None:
    """The language of the audio track the player names. While it names none, only a file whose
    tracks all speak the same one is certain."""
    named = _in_use(session, "Audio")
    spoken = {language_of_track(track) for track in ([named] if named else _tracks(session, "Audio"))}
    return spoken.pop() if len(spoken) == 1 else None


def playing_subtitle(session: dict) -> dict:
    """The subtitles on screen, empty when the player names none: a file holds many nobody shows."""
    return _in_use(session, "Subtitle") or {}


def language_of_track(track: dict) -> str | None:
    """No longer than the column holds: the media server passes on whatever the file says."""
    return (track.get("Language") or track.get("DisplayLanguage") or "")[:LANGUAGE_LENGTH] or None
