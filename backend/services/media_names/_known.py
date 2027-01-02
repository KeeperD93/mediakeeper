"""Name a file whose title and number the page already knows: only the writing of the name is left."""
from pydantic import BaseModel, ConfigDict, Field

from ._propose import cut_in, whole_name
from ._read import stem_of
from ._settings import NamingSettings
from ._write import Changes, Values

_LAST_NUMBER = 9999


class KnownFile(BaseModel):
    """A file, or an episode no file is known for yet."""
    model_config = ConfigDict(extra="forbid")
    is_series: bool
    title: str = Field(min_length=1, max_length=300)
    # That of the film in its own language: a cut it holds belongs to the title.
    original: str = Field("", max_length=300)
    year: int | None = Field(None, ge=1800, le=2200)
    season: int | None = Field(None, ge=0, le=_LAST_NUMBER)
    episode: int | None = Field(None, ge=0, le=_LAST_NUMBER)
    name: str = Field("", max_length=300)
    date: str = Field("", max_length=10)
    # Its present name. Without a file yet, anything that ends with the extension to give.
    current: str = Field(min_length=1, max_length=255)


def name_known(file: KnownFile, settings: NamingSettings, language: str) -> str | None:
    """The name this file should bear by these settings, ``None`` when they leave nothing of it."""
    episodes = None if file.episode is None else (file.episode, file.episode)
    values = Values(file.title, file.year, file.season, episodes, file.name, date=file.date)
    film = {"title": file.title, "original": file.original}
    cut = "" if file.is_series else cut_in(stem_of(file.current), film, language)
    model = settings.series if file.is_series else settings.movie
    return whole_name(file.current, model, values, settings.digits, Changes(rules=settings.rules_on()), cut)
