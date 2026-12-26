"""The recalculation of everybody's trophies and XP on their whole history. So far, its plan alone.

  - ``_policy``    rule by rule, whether a trophy may be taken back, and what the screen says of it
  - ``_context``   what every player is judged with, read once
  - ``_careful``   their history with each doubt answered the other way
  - ``_judge``     what becomes of a trophy; ``_standing`` of those earned by holding others
  - ``_outcome``   what is found for a player; ``_plan`` the whole of it, in order, ``_apart`` beside the server
  - ``_copy``      what everybody had before the last one, kept for a while
"""
from ._apart import plan_apart as plan_apart
from ._copy import drop_old_copies as drop_old_copies
from ._outcome import Given as Given
from ._outcome import Kept as Kept
from ._outcome import PlayerPlan as PlayerPlan
from ._outcome import Redated as Redated
from ._outcome import Taken as Taken
from ._plan import Plan as Plan
from ._plan import plan_all as plan_all
