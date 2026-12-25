"""The tracks of a file, and which of them an Emby session is playing."""
from constants.playback import RESOLUTION_4K


def tracks_of(described: dict, kind: str) -> list[dict]:
    """Those of this kind, in the order of the file: a title, or one of its versions."""
    return [track for track in described.get("MediaStreams") or [] if track.get("Type") == kind]


def _tracks(session: dict, kind: str) -> list[dict]:
    return tracks_of(session.get("NowPlayingItem") or {}, kind)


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


def codec_of(track: dict) -> str | None:
    return (track.get("Codec") or "").upper() or None


def resolution_of(track: dict) -> str | None:
    height = track.get("Height") or 0
    if height >= 2100:
        return RESOLUTION_4K
    if height >= 1000:
        return "1080p"
    if height >= 700:
        return "720p"
    return "SD" if height > 0 else None


def language_of_track(track: dict) -> str | None:
    return track.get("Language") or track.get("DisplayLanguage") or None
