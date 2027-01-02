"""What is passed on from another server, Emby or TMDB: pictures, and videos for the trailers.

It comes out of the address of MediaKeeper, as its own pages do. Hence a list of what goes through,
and for a picture the type that its bytes have, whatever the other server calls it.
"""
import re
from typing import Final

PICTURE_TYPES: Final[frozenset[str]] = frozenset({"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"})

# Some servers still use this name for a JPEG.
_ANNOUNCED_PICTURES = PICTURE_TYPES | {"image/jpg"}
# Nothing said, or "some bytes": a file whose extension the server does not know.
_UNKNOWN = frozenset({"", "application/octet-stream", "binary/octet-stream"})
# Whole: several types in one header would leave the choice to the browser.
_VIDEO = re.compile(r"video/[a-z0-9.+-]+")


def picture_type(content: bytes) -> str | None:
    """The type of the picture that these first bytes begin, or None."""
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    if content[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    return None


def relayed_picture(content: bytes, announced: str | None) -> tuple[bytes, str] | None:
    """The bytes and their type, or None unless both the bytes and what was announced are a picture."""
    kind, said = picture_type(content), _essence(announced)
    return (content, kind) if kind and (said in _UNKNOWN or said in _ANNOUNCED_PICTURES) else None


def relayed_video_type(announced: str | None) -> str | None:
    """The type to give a video that is passed on as it comes, or None when it is not one."""
    said = _essence(announced)
    if said in _UNKNOWN:
        return "video/mp4"
    return said if _VIDEO.fullmatch(said) else None


def _essence(announced: str | None) -> str:
    return (announced or "").split(";", 1)[0].strip().lower()
