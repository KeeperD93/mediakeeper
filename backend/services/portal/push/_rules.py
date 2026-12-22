"""What becomes of a notification about to go to the phones of its reader.

The bell has it already: these rules only speak for the devices. They are read in one
order, and the first that answers settles it.
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from constants.notifications import CROSSING, SITUATIONS
from services.portal.notification_prefs import allows
from services.portal.notification_timing import Timing


class Rule(StrEnum):
    """The rules, in the order they are read. Two let a notification leave: ``CROSSES``
    at once, ``GROUPED`` alone or with the others of its window."""

    TURNED_OFF = "turned_off"
    CROSSES = "crosses"
    SUMMARY = "summary"
    QUIET = "quiet"
    GROUPED = "grouped"


@dataclass(frozen=True, slots=True)
class Reader:
    """How one member wants to be told, the defaults until they say."""

    choices: dict = field(default_factory=dict)
    timing: Timing = field(default_factory=Timing)


def rule_for(kind: str, reader: Reader, at: datetime) -> Rule:
    """The rule that answers for ``kind`` at this moment, on the clock of the instance."""
    situation = SITUATIONS.get(kind)
    mandatory = situation is not None and situation.mandatory
    if not mandatory and not allows(kind, reader.choices):
        return Rule.TURNED_OFF
    if kind in CROSSING:
        return Rule.CROSSES
    if reader.timing.summary_enabled:
        return Rule.SUMMARY
    if reader.timing.is_quiet(at.time()):
        return Rule.QUIET
    return Rule.GROUPED
