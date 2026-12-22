"""Which instance this is, and what it may do with nobody asking.

A dev, preprod or test instance starts from a copy of the production database and
inherits its settings: left alone, it would close real accounts on the media server
and write to the members' phones. Only the environment tells them apart: a role kept
in the database would be overwritten by the next copy.
"""
import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Final

from constants import env_vars

PRODUCTION: Final[str] = "production"
_PRODUCTION_NAMES: Final[frozenset[str]] = frozenset({"", "prod", PRODUCTION})
TEST_ROLES: Final[tuple[str, ...]] = ("dev", "preprod", "test")
# The list form of a compose file hands the quotes over with the value.
_AROUND_THE_WORD: Final[str] = " \t\r\n\"'"

# True for work nobody asked for. A task takes a copy of it as it is created,
# so whatever that work starts in turn carries it too.
_unattended: ContextVar[bool] = ContextVar("mk_unattended", default=False)


def instance_role() -> str:
    """The role the environment gives, ``production`` when it gives none.

    Any other word is returned as it is and never counts as production: a
    misspelt test instance must not act for real.
    """
    role = os.getenv(env_vars.MK_INSTANCE_ROLE, "").strip(_AROUND_THE_WORD).lower()
    return PRODUCTION if role in _PRODUCTION_NAMES else role


def is_production_instance() -> bool:
    return instance_role() == PRODUCTION


@contextmanager
def unattended_work(unattended: bool = True) -> Iterator[None]:
    """Mark what runs or starts inside as asked for by nobody, or by somebody."""
    token = _unattended.set(unattended)
    try:
        yield
    finally:
        _unattended.reset(token)


def may_reach_outside() -> bool:
    """Whether what runs now may change the media server or reach a phone."""
    return is_production_instance() or not _unattended.get()
