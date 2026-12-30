"""What a trophy that counts different things has counted so far: languages, genres, decades, libraries.

Read by the rule that gives the trophy, so the list and the counter cannot tell two stories. Only for the
player: nobody reads the details of somebody else.
"""
from typing import Final, TypedDict

from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.achievement import Achievement
from services.portal.trophy_rules import (
    Player,
    libraries_left,
    load_player,
    rule_key,
    things_counted,
)
from services.portal.xp_boost import load_library_names

_EXPLORER: Final = "library_explorer"
# By rule, what the page names the things by.
KINDS: Final[dict[str, str]] = {
    "audio_languages": "languages",
    "original_languages": "languages",
    "subtitle_languages": "languages",
    "genre_diversity": "genres",
    "decades_watched": "decades",
    _EXPLORER: "libraries",
}


class TrophyDetails(TypedDict):
    kind: str
    # Language codes, TMDB genre numbers (or the word of one TMDB does not number), first years of
    # the decades, names of the libraries.
    counted: list
    # How many more the trophy asks for today, even once it is unlocked: what it was given for may
    # count no more.
    left: int


def _rule_of(trophy: Achievement) -> str | None:
    """The rule that counts its things; ``None`` when it counts none, or for a secret."""
    key = rule_key(trophy.id, trophy.condition_type)
    return key if key in KINDS and not trophy.secret else None


def has_details(trophy: Achievement) -> bool:
    return _rule_of(trophy) is not None


async def get_trophy_details(db: AsyncSession, user_id: int, trophy_id: str) -> TrophyDetails | None:
    """``None`` for a trophy that has none to tell, or that does not exist: a secret one reads the same."""
    trophy = await db.get(Achievement, trophy_id)
    key = _rule_of(trophy) if trophy else None
    if trophy is None or key is None:
        return None
    player = await load_player(db, user_id, [key])
    if player is None:
        counted, left = [], 0
    elif key == _EXPLORER:
        counted, left = await _libraries(db, player)
    else:
        counted = things_counted(key, player)
        left = max(trophy.threshold - len(counted), 0)
    return {"kind": KINDS[key], "counted": counted, "left": left}


async def _libraries(db: AsyncSession, player: Player) -> tuple[list[str], int]:
    """Those left are only numbered: the media server may hide some from this player, name included."""
    left = libraries_left(player)
    names = await load_library_names(db)
    return [names[library] for library in player.libraries if library not in left and library in names], len(left)
