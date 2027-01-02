"""What a page asks for a selection of files, and the names proposed for them."""
from pydantic import BaseModel, ConfigDict, Field

from constants.media_names import State, Why

from ._numbers import Wish
from ._settings import NamingSettings
from ._write import Case, Changes

_LAST_NUMBER = 9999


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChosenTitle(_Strict):
    """A title picked by hand: one of TMDB, or without ``id`` one typed that it does not have."""
    id: int | None = None
    is_series: bool
    title: str = Field(min_length=1, max_length=300)
    year: int | None = Field(None, ge=1800, le=2200)
    # What TMDB says besides: nothing of it makes the name, but where the title is put away depends on it.
    original: str = Field("", max_length=300)
    genre_ids: list[int] = Field([], max_length=50)
    language: str = Field("", max_length=10)


class AskedFile(_Strict):
    """A file of the selection, and what was decided by hand for it."""
    path: str = Field(min_length=1, max_length=4096)
    title: ChosenTitle | None = None
    season: int | None = Field(None, ge=0, le=_LAST_NUMBER)
    skips_one: bool = False
    holds_two: bool = False

    def wish(self) -> Wish:
        return Wish(self.season, self.skips_one, self.holds_two)


class Asked(_Strict):
    """A selection to name, in the order of the list, and how the page says to do it."""
    files: list[AskedFile] = Field(min_length=1, max_length=5000)
    # For all those without one of their own, as the kind, the season and the number of the first file.
    title: ChosenTitle | None = None
    is_series: bool | None = None
    season: int | None = Field(None, ge=0, le=_LAST_NUMBER)
    start: int | None = Field(None, ge=0, le=_LAST_NUMBER)
    naming: NamingSettings = Field(default_factory=NamingSettings)
    find: str = Field("", max_length=255)
    replace: str = Field("", max_length=255)
    spaces: bool = False
    case: Case = Case.AS_IS

    def changes(self) -> Changes:
        return Changes(self.find, self.replace, self.naming.rules_on(), self.spaces, self.case)


class NamedFile(BaseModel):
    path: str
    name: str | None
    state: State
    why: Why | None = None
    # Its place in ``titles``.
    title: int
    season: int | None = None
    first: int | None = None
    last: int | None = None
    # The languages its name announces, or that of its folder.
    audio: str = ""


class NamedTitle(BaseModel):
    """A title of the selection, and what TMDB knows of it."""
    is_series: bool
    # What was read in the names, and looked up.
    searched: str
    found: dict | None
    others: list[dict]
    is_sure: bool
    seasons: list[dict] = []
    # The episodes already aired that no file of the same season is.
    missing: list[dict] = []


class Proposal(BaseModel):
    files: list[NamedFile]
    titles: list[NamedTitle]
    # TMDB did not answer: nothing says that it does not know.
    is_silent: bool
    # Enough was asked for one call: the same one, sent again, goes on from there.
    is_partial: bool
