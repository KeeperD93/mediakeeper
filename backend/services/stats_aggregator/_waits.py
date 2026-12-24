"""When to ask the media server again about a title it says nothing of, or chokes on.

Less and less often, up to once a day. Kept in memory: a restart asks about them all.
"""
import time
from collections.abc import Iterable

LONGEST_WAIT_SECONDS = 24 * 3600
_FIRST_WAIT_SECONDS = 3600
_until: dict[tuple[str, str], tuple[float, int]] = {}  # (pass, item id) -> (asked again from, how long it waited)


def due(task: str, item_ids: Iterable[str]) -> list[str]:
    """Those the pass ``task`` can ask about by now, in the order given."""
    now = time.monotonic()
    return [item_id for item_id in item_ids if _until.get((task, item_id), (now, 0))[0] <= now]


def space_out(task: str, item_id: str, *, settled: bool = False, first_wait: int = _FIRST_WAIT_SECONDS) -> None:
    """Twice as long as the last time. ``settled``: nothing is missing of that title any more."""
    _, waited = _until.pop((task, item_id), (0, 0))
    if not settled:
        wait = min(max(waited * 2, first_wait), LONGEST_WAIT_SECONDS)
        _until[task, item_id] = (time.monotonic() + wait, wait)
