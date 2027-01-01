"""How long the episodes of a series found again last: an import only says how long it was played.

Too long, a trophy waits. Too short, it goes to who stopped half way: TMDB says 42 minutes of an end that lasts 84. So
what is kept is the longest of what TMDB says and what is known of the file. That is what the media server said of it or,
when it said nothing, what half of the members who saw it to its end played: one of them alone can have left it open.
"""
from collections import defaultdict
from collections.abc import Collection, Hashable

from constants.playback import TICKS_PER_SECOND
from services.portal._watch_threshold import WATCHED_THRESHOLD

from ._proof import Group, Place, PlayedEpisode
from ._recognise import Found

_TICKS_PER_MINUTE = 60 * TICKS_PER_SECOND
# As many as one file holds, or an evening: TMDB can have the length of any other for an end of two hours. Played for
# longer, it was left open.
_MOST_EPISODES = 3
_AN_EVENING = 180 * _TICKS_PER_MINUTE


def lengths_of(group: Group, found: Found) -> dict[int, int]:
    """In ticks, for the plays ``found`` that miss it, place by place: some imports give one id to a whole series. An
    episode TMDB has no length for takes the longest of its season."""
    longest: dict[int, int] = defaultdict(int)
    for (season, _), minutes in found.minutes.items():
        longest[season] = max(longest[season], minutes)
    at: dict[Place, list[PlayedEpisode]] = defaultdict(list)
    for play in group.plays:
        if play.place and play.play_id in found.every_play:
            at[play.place].append(play)
    lengths: dict[int, int] = {}
    for place, plays in at.items():
        missing = [play.play_id for play in plays if play.without_length and play.play_id in found.plays]
        if missing and (minutes := found.minutes.get(place) or longest[place[0]]):
            lengths |= dict.fromkeys(missing, _length(minutes * _TICKS_PER_MINUTE, plays))
    return lengths


def _length(listed: int, plays: Collection[PlayedEpisode]) -> int:
    """Of the episode of these ``plays``, that TMDB has ``listed`` for so long."""
    if said := max(play.length for play in plays):
        return max(listed, said)
    played: dict[Hashable, int] = {}
    for play in plays:
        if listed * WATCHED_THRESHOLD <= play.played <= max(listed * _MOST_EPISODES, _AN_EVENING):
            played[play.witness] = max(play.played, played.get(play.witness, 0))
    longest = sorted(played.values())
    return max(listed, longest[len(longest) // 2]) if longest else listed
