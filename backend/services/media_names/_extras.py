"""The extras of a video, told by the end of their name, as media servers read it."""
from collections.abc import Container

from constants.video_files import EXTRA_ENDING


def extra_of(stem: str, there: Container[str]) -> str | None:
    """The video beside it that this one is an extra of: "Test Movie-scene" when "Test Movie" is ``there``."""
    ending = EXTRA_ENDING.search(stem)
    video = stem[: ending.start()] if ending else ""
    return video if video and video in there else None


__all__ = ["extra_of"]
