"""File / folder name construction and sanitisation."""
import re


def sanitize_filename(name: str, kept: str = "") -> str:
    """The name without the signs a disk refuses, for a file as for a folder: a colon becomes a dash, a slash a space.
    ``kept``: the name it has now, whose signs its disk takes.

    Split and joined, in linear time: ``\\s*:\\s*`` was quadratic on a long run of spaces.
    """
    name = re.sub(r'[/\\]', ' ', name)
    left = ''.join(sign for sign in name if sign not in '<>"|?*' or sign in kept)
    stem, dot, extension = left.rpartition('.')
    # "Who is it ?.mkv" leaves no space before its extension.
    name = f'{stem.rstrip()}.{extension}' if dot and extension.isalnum() and left != name else left
    if ':' in name and ':' not in kept:
        name = ' - '.join(part.strip() for part in name.split(':'))
    return ' '.join(name.split())


def build_movie_name(title: str, year: str, quality: str = "", ext: str = "") -> str:
    """Build a movie filename: ``Title (year) [quality].ext``.

    ``year``, ``quality`` and ``ext`` are optional and omitted when empty.
    The result is run through ``sanitize_filename``.
    """
    name = f"{title} ({year})" if year else title
    if quality:
        name += f" [{quality}]"
    if ext:
        name += ext
    return sanitize_filename(name)


def build_series_folder_name(title: str, year: str = "") -> str:
    """Build a series folder name: ``Title (year)`` (year omitted when empty)."""
    name = f"{title} ({year})" if year else title
    return sanitize_filename(name)


def build_episode_name(series: str, season: int, episode: int, title: str, ext: str = "") -> str:
    """Build an episode filename: ``Series - SssEee - Title.ext``.

    ``season`` and ``episode`` are zero-padded to 2 digits and must be
    non-negative; a negative value raises ``ValueError``. This is defence
    in depth — the HTTP boundary already enforces ``ge=0`` via the Pydantic
    schema, but the helper can also be called from scripts/tests.
    """
    if season < 0 or episode < 0:
        raise ValueError("season and episode must be non-negative")
    name = f"{series} - S{season:02d}E{episode:02d} - {title}"
    if ext:
        name += ext
    return sanitize_filename(name)
