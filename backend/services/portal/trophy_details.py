"""What a trophy that counts different things has counted so far: languages, genres, decades, libraries.

Read by the rule that gives the trophy, so the list and the counter cannot tell two stories. Only for the
player: nobody reads the details of somebody else.
"""
from typing import Final, TypedDict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from models.portal.achievement import Achievement
from services.library_access import load_library_access
from services.portal.achievements_utils import _player_identity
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
    # Their names, when all of them can be told.
    left_names: list[str]
    # When the first play was recorded: what was watched before counts for nothing.
    since: str | None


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
    left_names: list[str] = []
    if player is None:
        counted, left = [], 0
    elif key == _EXPLORER:
        counted, left, left_names = await _libraries(db, user_id, player)
    else:
        counted = things_counted(key, player)
        left = max(trophy.threshold - len(counted), 0)
    first = to_utc(await db.scalar(select(func.min(PlaybackSession.started_at))))
    return {
        "kind": KINDS[key], "counted": counted, "left": left, "left_names": left_names,
        "since": first.isoformat() if first else None,
    }


async def _libraries(db: AsyncSession, user_id: int, player: Player) -> tuple[list[str], int, list[str]]:
    """Those left are only numbered unless this player is known to open every one of them: the media
    server may hide some, name included."""
    left = libraries_left(player)
    names = await load_library_names(db)
    access, player_id = await load_library_access(db), (await _player_identity(db, user_id)).emby_user_id
    can_be_told = all(library in names and access.is_open(player_id, library, names[library]) for library in left)
    # However old the settings are: a library closed or renamed since would give its new name away.
    hidden = left.union(access.closed.get(player_id or "", ()))
    return (
        [
            name for library, name in names.items()
            if library in player.libraries and library not in hidden and access.names.get(library, name) == name
        ],
        len(left), [names[library] for library in left] if can_be_told else [],
    )
