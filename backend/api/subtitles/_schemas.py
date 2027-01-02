"""Pydantic schemas for the subtitle endpoints."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SearchRequest(BaseModel):
    query: str = ""
    imdb_id: str = ""
    tmdb_id: str = ""
    season: int = 0
    episode: int = 0
    languages: str = ""
    file_path: str = ""      # pour hash automatique


class DownloadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: int
    destination: str              # chemin complet du fichier .srt a ecrire
    item_id: str = ""             # pour refresh Emby apres
    # Metadata for l'history (optionnels, envoyes par le frontend)
    media_name: str = ""
    media_type: str = ""
    series_name: str = ""
    season: int = 0
    episode: int = 0
    subtitle_id: str = ""
    file_name: str = ""
    language: str = ""
    quality_score: float = 0
    hash_match: bool = False
    hearing_impaired: bool = False
    foreign_parts_only: bool = False
    from_trusted: bool = False
    ai_translated: bool = False
    media_duration_sec: float = 0  # pour detection desync
    overwrite: bool = False  # set once the user agreed to replace the file in place


class DeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str


class ShownStream(BaseModel):
    """An embedded track as the screen showed it."""
    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=0)
    type: Literal["audio", "subtitle"]
    language: str = Field(max_length=64)
    title: str = Field(max_length=4096)


class RemoveStreamsOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str = Field(min_length=1, max_length=64)
    streams: list[ShownStream] = Field(min_length=1, max_length=500)
    file_size: int = Field(ge=0)  # that of the file when its tracks were read


class ScanRequest(BaseModel):
    languages: list[str] | None = None
    library: str = ""


class ProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=100)
    languages: list[str] = ["fre", "eng"]
    include_hi: bool = False
    include_forced: bool = True
    exclude_ai: bool = True
    exclude_machine: bool = True
    prefer_trusted: bool = True
    prefer_hash_match: bool = True
    auto_download: bool = False
    min_score: float = 3.0


class AvailableCountItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    imdb_id: str = ""
    tmdb_id: str = ""
    type: str = ""


class AvailableCountRequest(BaseModel):
    items: list[AvailableCountItem]


class CompareRequest(BaseModel):
    file_id_a: int
    file_id_b: int
    media_duration_sec: float = 0


class FixEncodingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str


class ShiftSrtRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    offset_ms: int  # positif = retarder, negatif = avancer


class BatchDownloadItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    emby_item_id: str = ""
    file_path: str = ""
    file_size: int = Field(default=0, ge=0)  # as the media server says, 0 when it does not
    media_name: str = ""
    type: str = ""
    imdb_id: str = ""
    tmdb_id: str = ""
    series_name: str = ""
    season: int = 0
    episode: int = 0
    series_imdb_id: str = ""


class BatchDownloadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BatchDownloadItem]
    profile_id: int = 0


class AuditRequest(BaseModel):
    languages: list[str] | None = None
    library: str = ""
    checks: list[str] = ["missing", "forced", "image_only"]


class BatchRemoveStreamsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operations: list[RemoveStreamsOperation] = Field(min_length=1, max_length=1000)
    # Told that the other tracks keep their language without its region, « fr-CA » read « fre ».
    accept_region_loss: bool = False
