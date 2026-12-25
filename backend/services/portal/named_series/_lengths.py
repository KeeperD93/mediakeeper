"""How long the episodes of a series found again last: an import only says how long it was played.

Too long, a trophy waits. Too short, it goes to who stopped half way: TMDB says 42 minutes of an end that lasts 84. So
what is kept is the longest of what is known.
"""
from collections import defaultdict

from constants.playback import TICKS_PER_SECOND

from ._proof import Group, Place
from ._recognise import Found

_TICKS_PER_MINUTE = 60 * TICKS_PER_SECOND


def lengths_of(group: Group, found: Found) -> dict[int, int]:
    """In ticks, for the plays ``found`` that miss it, place by place: some imports give one id to a whole series. An
    episode TMDB has no length for takes the longest of its season."""
    known: dict[Place, int] = defaultdict(int)
    for play in group.plays:
        if play.place:
            known[play.place] = max(known[play.place], play.lasts)
    longest: dict[int, int] = defaultdict(int)
    for (season, _), minutes in found.minutes.items():
        longest[season] = max(longest[season], minutes)
    return {
        play.play_id: max((found.minutes.get(play.place) or longest[play.place[0]]) * _TICKS_PER_MINUTE, known[play.place])
        for play in group.plays
        if play.play_id in found.plays and play.without_length and play.place and longest[play.place[0]]
    }
