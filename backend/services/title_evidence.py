"""Whether a past play and a title of the library are the same work, once the id no longer
says so: two films can bear one name, a remake and the one it replaced."""
import re
from collections.abc import Iterable

from constants.playback import TICKS_PER_SECOND

# Two copies of a title differ by a few credits, two films of one name by more.
SAME_CUT = 0.02
# The year of release in a file name, « Test Movie (1984).mkv » or « Test.Movie.1984.mkv ».
_YEAR = re.compile(r"(?<=[\s._(\[-])(?:19|20)\d{2}(?=[\s._)\]-])")


def same_cut(runtime_ticks: int | None, known: Iterable[int]) -> bool:
    """The runtime of one of the versions, or nearly; an unknown one is nobody's."""
    return bool(runtime_ticks) and any(abs(runtime_ticks - other) <= other * SAME_CUT for other in known)


def same_file(runtime_ticks: int | None, known: Iterable[int]) -> bool:
    """The same runtime to the second, which two titles hardly share by chance."""
    return bool(runtime_ticks) and any(abs(runtime_ticks - other) <= TICKS_PER_SECOND for other in known)


def other_year(file_name: str | None, years: Iterable[int]) -> bool:
    """The file played names a year, and none is that of the title, give or take one: two
    countries do not always agree. ``False`` as soon as either side says nothing."""
    named = {int(year) for year in _YEAR.findall(file_name or "")}
    known = set(years)
    return bool(named and known) and all(abs(year - other) > 1 for year in named for other in known)
