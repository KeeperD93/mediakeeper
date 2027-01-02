"""What is done to the files of the media from the file manager: planned as a whole, written down, and taken back."""
from ._emptied import Emptied, find_emptied
from ._line import Line, Mark, mark_of, seen_at
from ._merge import can_join, spread
from ._order import same_name
from ._runner import (
    ask_to_stop,
    count_going,
    settle_interrupted,
    settle_left,
    start,
    stop_all,
)
from ._store import (
    forget_all,
    left_to_undo,
    list_gestures,
    read_gesture,
    read_lines,
    write_asked,
)
from ._trash import is_gone, is_home
from ._undo import to_take_back
from ._wanted import Wanted

__all__ = [
    "Emptied",
    "Line",
    "Mark",
    "Wanted",
    "ask_to_stop",
    "can_join",
    "count_going",
    "find_emptied",
    "forget_all",
    "is_gone",
    "is_home",
    "left_to_undo",
    "list_gestures",
    "mark_of",
    "read_gesture",
    "read_lines",
    "same_name",
    "seen_at",
    "settle_interrupted",
    "settle_left",
    "spread",
    "start",
    "stop_all",
    "to_take_back",
    "write_asked",
]
