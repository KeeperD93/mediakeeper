"""The rule of every trophy, as a calculation: a :class:`Player` in, a :class:`Progress` out.

``load_player`` reads what the asked rules need, ``RULES[key].read(player)`` answers, and nothing
here writes: ``achievements.check_all_achievements`` alone unlocks, pays and announces.

  - ``_progress``   the answer: a value and the date of each step
  - ``_player``     the question: everything known of one player, and ``Rule``
  - ``_play``       one play of theirs, and the title it was of; ``_others`` those of the others
  - ``_works``      the titles the libraries hold, and which are one work; ``_proofs`` those a play proves
  - ``_load``, ``_rows``, ``_inventory``, ``_counters``, ``_lists``   the database side of it, read only;
    ``_shared`` what of it is the same for everybody
  - ``_doubts``     what was lost since, that no date can be worked out without
  - ``_registry``   ``RULES``, the order they are asked in, and those no play can move
  - ``_viewing``    films, series and episodes watched to the end; ``_series`` whole seasons and series,
    ``_finished`` those the libraries hold no more
  - ``_titles``     year, language, genres, library and picture of a title
  - ``_calendar``   hours, festive days, weekends and runs of days
  - ``_endurance``  time watched; ``_company`` alone, together or first
  - ``_account``    everything beside watching; ``_held`` trophies earned by holding others
"""
from ._account import COMPETITOR_POSITIONS
from ._counters import POLLS_ANSWERED
from ._doubts import load_lost_gains
from ._finished import Finished, Kept, Known, still_finished
from ._inventory import goes_beyond, load_libraries, scan_stands
from ._load import load_player, load_titles
from ._others import Others
from ._play import (
    EPISODE,
    MAY_BE_OPEN,
    MOVIE,
    Play,
    Title,
    bears_its_series,
    length_unknown,
    title_among,
)
from ._player import Need, Player, Rule
from ._progress import Progress
from ._registry import BESIDE_WATCHING, RULES, rule_key
from ._rows import finished_at, load_others, on_clock
from ._series import FINISHED
from ._shared import Shared
from ._titles import libraries_left, things_counted
from ._works import SETTLING, Inventory, Library, are_known

__all__ = [
    "BESIDE_WATCHING",
    "COMPETITOR_POSITIONS",
    "EPISODE",
    "FINISHED",
    "MAY_BE_OPEN",
    "MOVIE",
    "POLLS_ANSWERED",
    "RULES",
    "SETTLING",
    "Finished",
    "Inventory",
    "Kept",
    "Known",
    "Library",
    "Need",
    "Others",
    "Play",
    "Player",
    "Progress",
    "Rule",
    "Shared",
    "Title",
    "are_known",
    "bears_its_series",
    "finished_at",
    "goes_beyond",
    "length_unknown",
    "libraries_left",
    "load_libraries",
    "load_lost_gains",
    "load_others",
    "load_player",
    "load_titles",
    "on_clock",
    "rule_key",
    "scan_stands",
    "still_finished",
    "things_counted",
    "title_among",
]
