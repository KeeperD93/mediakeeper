"""Pydantic schemas for the authentication endpoints."""
import re
import unicodedata
from typing import Literal, LiteralString

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from pydantic_core import PydanticCustomError

from core.account_names import fold_account_name
from core.security import MAX_BCRYPT_PASSWORD_BYTES, password_byte_length


class LoginRequest(BaseModel):
    """Rejects unknown keys so a hostile client can't probe for hidden
    fields and a buggy client that mistypes a key (e.g. ``passwd``
    instead of ``password``) fails loudly with 422 instead of being
    silently authenticated against the wrong field."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=500)
    # Left out by a script, the sign-in stays short; the page always says.
    remember: bool = False

    @field_validator("username")
    @classmethod
    def _username_fits_the_records(cls, value: str) -> str:
        # A blank name escapes the per-name counter, a control character forges log
        # lines or breaks the database query, and lower-casing can lengthen a name
        # ("İ" becomes two characters) past the 100 characters sign-in records keep.
        if not value.strip() or any(unicodedata.category(char) == "Cc" for char in value):
            raise ValueError("username_invalid")
        if len(fold_account_name(value)) > 100:
            raise ValueError("username_too_long")
        return value


class LogoutRequest(BaseModel):
    """The address this browser gets its notifications at, when it has one."""

    model_config = ConfigDict(extra="forbid")

    # Far past the longest address held: a refusal here would keep somebody signed in.
    endpoint: str | None = Field(None, max_length=4096)


def _broken_rule(code: LiteralString) -> PydanticCustomError:
    """The code is the entry's ``type`` in the 422; the interface words it."""
    return PydanticCustomError(code, code)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str
    new_password:     str
    confirm_password: str

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v):
        if len(v) < 12:
            raise _broken_rule("password_too_short")
        if password_byte_length(v) > MAX_BCRYPT_PASSWORD_BYTES:
            raise _broken_rule("password_too_long")
        if not re.search(r'[A-Z]', v):
            raise _broken_rule("password_no_upper")
        if not re.search(r'[0-9]', v):
            raise _broken_rule("password_no_digit")
        if not re.search(r'[^A-Za-z0-9]', v):
            raise _broken_rule("password_no_special")
        if len(set(v)) < 12:
            raise _broken_rule("password_few_unique")
        return v


class PreferencesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme:             str = "dark"  # dark|light|amoled|slate|nord|mocha|aurora|cinema|cassette|obsidian|sakura
    sidebar_collapsed: bool = False
    accent:            str = "indigo"
    locale:            str = "fr"
    radius:            int = 12
    particles:         bool = True
    glow:              float = 1.0
    # Which version of the media manager opens.
    file_manager:      Literal["classic", "new"] = "classic"
    # Whether its new version was shown around: once by itself, then when asked for.
    file_manager_tour: bool = False


class LocaleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    locale: str = Field(..., min_length=2, max_length=8)


class TableColumnsRequest(BaseModel):
    """Persist one resizable table's column widths (px) for the current user."""

    model_config = ConfigDict(extra="forbid")

    table:  str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    # StrictInt rejects booleans (a JSON ``true`` would otherwise coerce to 1).
    widths: list[StrictInt] = Field(..., min_length=1, max_length=64)

    @field_validator("widths")
    @classmethod
    def widths_in_range(cls, v):
        if any(w < 0 or w > 2000 for w in v):
            raise ValueError("column width out of range")
        return v
