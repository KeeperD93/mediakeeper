"""The names of media files: read what one tells, and write the one it should bear."""
from ._audio import audio_in, common_audio, mark_of, mark_with
from ._catalogue import Catalogue, same_title
from ._extras import extra_of
from ._known import KnownFile, name_known
from ._proposal import Asked, Proposal
from ._propose import cuts_beside, propose
from ._read import (
    Bare,
    Title,
    Told,
    bare_episodes,
    fill_bare_numbers,
    is_season_folder,
    read_name,
    read_title,
    season_of_folder,
    stem_of,
)
from ._seasons import SeasonName, read_season_name, usual_name
from ._selection import Place
from ._settings import NamingSettings, get_naming, save_naming, why_refused
from ._write import (
    Case,
    Changes,
    Rule,
    Values,
    fill_model,
    is_safe_expression,
    season_folder_name,
    write_name,
)

__all__ = [
    "Asked",
    "Bare",
    "Case",
    "Catalogue",
    "Changes",
    "KnownFile",
    "NamingSettings",
    "Place",
    "Proposal",
    "Rule",
    "SeasonName",
    "Title",
    "Told",
    "Values",
    "audio_in",
    "bare_episodes",
    "common_audio",
    "cuts_beside",
    "extra_of",
    "fill_bare_numbers",
    "fill_model",
    "get_naming",
    "is_safe_expression",
    "is_season_folder",
    "mark_of",
    "mark_with",
    "name_known",
    "propose",
    "read_name",
    "read_season_name",
    "read_title",
    "same_title",
    "save_naming",
    "season_folder_name",
    "season_of_folder",
    "stem_of",
    "usual_name",
    "why_refused",
    "write_name",
]
