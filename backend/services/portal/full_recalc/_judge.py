"""What becomes of each trophy a player holds, or has earned, on the history of today.

One that is no longer proved goes when everything says so: it can be taken back at all, nobody gave it, it
was paid, it was won before these rules, nothing that counted then is lost, and no reading of what is
left in doubt gives it. In any doubt, it stays.
"""
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from constants.full_recalc import KeptBecause, TakenBecause
from services.portal.trophy_rules import (
    POLLS_ANSWERED,
    RULES,
    Need,
    Player,
    Progress,
)

from ._careful import Careful
from ._outcome import Given, Kept, Redated, Taken
from ._policy import ENDURANCE, NEVER_TAKEN, STANDING, TAKEN_BECAUSE

type Outcome = Given | Redated | Taken | Kept
_ON_PLAYS = frozenset({Need.PLAYS, Need.BREAKS, Need.OTHERS})
_PAUSES = "secret_pipi"
# Their sentence tells of the past: the longest run, what was whole on the day.
_OF_THE_PAST = frozenset({TakenBecause.RUN_OF_DAYS, TakenBecause.WHOLE_ON_THE_DAY})


@dataclass(frozen=True)
class Trophy:
    """A tier: what it asks for and brings, before any bonus."""

    id: str
    rule: str
    threshold: int
    xp: int


@dataclass(frozen=True)
class Past:
    """What the installation went through, that tells how a trophy may have been won."""

    # When it began to follow these rules, while its past waits to be recalculated. Nothing goes otherwise.
    updated_at: datetime | None = None
    # When an older history was imported, while it waits as well: it gives and dates, and proves nobody wrong.
    imported_at: datetime | None = None
    # When it was first told its time zone: the hour was that of Greenwich before.
    zone_saved_at: datetime | None = None
    # Its zone today, and those it may have been in until each of these moments, oldest first.
    zone: str | None = None
    zones_left: Sequence[tuple[datetime, str]] = ()
    first_pause: datetime | None = None
    # When the time watched began to be measured: that of the plays before is an estimate.
    first_measure: datetime | None = None
    first_reading: datetime | None = None
    # The last time plays of anybody were erased.
    erased_at: datetime | None = None
    # The trophies of this player still to be judged so, all of them while ``None``: a recalculation did the others.
    left: Collection[str] | None = None

    def awaits(self, trophy: Trophy) -> bool:
        """Whether this one waits to be recalculated: it is done once."""
        return self.updated_at is not None and (self.left is None or trophy.id in self.left)

    def was_given_late(self, trophy: Trophy, won_at: datetime, at: datetime) -> bool:
        """Whether a check gave it for what had just been brought to it, some time after the day it was earned."""
        brought_at = (self.updated_at if self.awaits(trophy) else None, self.imported_at)
        return any(moment and at < moment <= won_at for moment in brought_at)

    def before_the_rules(self, trophy: Trophy, won_at: datetime) -> bool:
        """Whether it was won by other rules, or by these on another clock."""
        if self.updated_at is None:
            return False
        return won_at < self.updated_at or self._was_on_greenwich(trophy, won_at)

    def _was_on_greenwich(self, trophy: Trophy, won_at: datetime) -> bool:
        return bool(RULES[trophy.rule].by_the_clock and self.zone_saved_at and won_at < self.zone_saved_at)

    def was_on_another_clock(self, trophy: Trophy, won_at: datetime) -> bool:
        """Whether it may have been won in another zone, chosen then and left since: it was right there, and nothing
        keeps the days it had. One left and taken again is the same clock."""
        until = next((left_at for left_at, _ in self.zones_left if won_at < left_at), None)
        return (
            RULES[trophy.rule].by_the_clock and any(zone != self.zone for left_at, zone in self.zones_left if left_at == until)
            and not self._was_on_greenwich(trophy, won_at)
        )

    def was_an_estimate(self, trophy: Trophy, won_at: datetime) -> bool:
        """Whether it was won on time nothing had measured yet: it proves nothing, then."""
        return trophy.rule in ENDURANCE and (self.first_measure is None or won_at < self.first_measure)


@dataclass(frozen=True)
class Holder:
    """One player, with the trophies they hold."""

    user_id: int
    player: Player
    # Trophy -> when it was won, if anything says so.
    held: Mapping[str, datetime | None]
    # Trophy -> the XP it brought, for those the ledger has a row of.
    paid: Mapping[str, int]
    gifts: Collection[str] = frozenset()
    # Trophy -> how far they were when it was won: less than it asks for today, if that went up since.
    won_with: Mapping[str, int] = field(default_factory=dict)
    # The last time plays of theirs were erased.
    erased_at: datetime | None = None
    _answers: dict[str, Progress | None] = field(default_factory=dict, compare=False, repr=False)

    def answer(self, rule: str) -> Progress | None:
        """What a rule says of them, asked once for all its tiers."""
        if rule not in self._answers:
            self._answers[rule] = RULES[rule].read(self.player)
        return self._answers[rule]


@dataclass(frozen=True)
class InQuestion:
    """No longer proved, and nothing yet that keeps it."""

    trophy: Trophy
    found: int
    won_at: datetime


def left_alone(trophy: Trophy, holder: Holder, past: Past) -> KeptBecause | None:
    """Why one no longer proved stays whatever became of the plays, ``None`` when it does not."""
    won_at = holder.held[trophy.id]
    if trophy.id in holder.gifts:
        return KeptBecause.GIFT
    if never := NEVER_TAKEN.get(trophy.rule):
        return never
    if past.updated_at is None:
        return KeptBecause.WON_WITH_THESE_RULES
    if not past.awaits(trophy):
        return KeptBecause.ALREADY_RECALCULATED
    if won_at is None:
        return KeptBecause.UNDATED
    if not past.before_the_rules(trophy, won_at):
        return KeptBecause.WON_WITH_THESE_RULES
    if trophy.rule in ENDURANCE:
        return None if past.was_an_estimate(trophy, won_at) else KeptBecause.WON_SINCE_THE_MEASURE
    return None if trophy.id in holder.paid else KeptBecause.NO_XP_ROW


def given(trophy: Trophy, holder: Holder, progress: Progress) -> Given:
    """The row a trophy taken by hand has left behind pays it already."""
    return Given(trophy.id, progress.reached(trophy.threshold), 0 if trophy.id in holder.paid else trophy.xp, progress.toward(trophy.threshold))


def redated(trophy: Trophy, holder: Holder, past: Past, at: datetime | None) -> Redated | None:
    """The check that followed the update, or an import, dated from that day what the past had earned, with the bonus
    of the moment. A day nothing says is not replaced: it may be the true one."""
    won_at = holder.held[trophy.id]
    # The polls came with the update, so the past earned nothing by them: what one pays only names its day,
    # and on that of the update it seems to come before.
    if won_at is None or trophy.id in holder.gifts or trophy.rule == POLLS_ANSWERED:
        return None
    was_an_estimate = past.awaits(trophy) and past.was_an_estimate(trophy, won_at)
    if not was_an_estimate and (at is None or not past.was_given_late(trophy, won_at, at)):
        return None
    return Redated(trophy.id, won_at, at, trophy.xp - holder.paid.get(trophy.id, trophy.xp))


def below_what_stays(trophies: Iterable[Trophy], staying: Collection[str]) -> frozenset[str]:
    """The tiers under one that stays: whatever keeps the third, the first two were won on the way."""
    highest: dict[str, int] = {}
    for trophy in trophies:
        if trophy.id in staying:
            highest[trophy.rule] = max(trophy.threshold, highest.get(trophy.rule, 0))
    return frozenset(trophy.id for trophy in trophies if trophy.threshold < highest.get(trophy.rule, 0))


class NotTold(Exception):
    """The libraries, or TMDB, have not told enough for the rule to answer."""


def judge(trophy: Trophy, holder: Holder, past: Past) -> Outcome | InQuestion | None:
    """``None`` for what does not move, proved or still to earn. Raises ``NotTold`` when the rule cannot answer."""
    progress = holder.answer(trophy.rule)
    if progress is None:
        raise NotTold(trophy)
    if progress.met(trophy.threshold):
        if trophy.id not in holder.held:
            return given(trophy, holder, progress)
        return redated(trophy, holder, past, progress.reached(trophy.threshold))
    if trophy.id not in holder.held:
        return None
    won_at, reason = holder.held[trophy.id], left_alone(trophy, holder, past)
    if won_at is None or reason:
        return Kept(trophy.id, reason or KeptBecause.UNDATED)
    if past.was_an_estimate(trophy, won_at):
        return taken(trophy, holder, progress)
    if reason := _shaken(trophy, holder, past, won_at):
        return Kept(trophy.id, reason)
    return InQuestion(trophy, progress.toward(trophy.threshold), won_at)


def _shaken(trophy: Trophy, holder: Holder, past: Past, won_at: datetime) -> KeptBecause | None:
    """What was lost since this one was won, and may have proved it."""
    rule = RULES[trophy.rule]
    if past.was_on_another_clock(trophy, won_at):
        return KeptBecause.WON_ON_ANOTHER_CLOCK
    if trophy.rule == _PAUSES and (past.first_pause is None or won_at < past.first_pause):
        return KeptBecause.BEFORE_PAUSES_WERE_KEPT
    if Need.PLAYS in rule.needs and len(holder.player.dated) < len(holder.player.plays):
        return KeptBecause.PLAYS_LOST
    return plays_gone(rule.needs, holder, past, won_at)


def plays_gone(needs: Collection[Need], holder: Holder, past: Past, won_at: datetime) -> KeptBecause | None:
    """Whether plays there were then, that ``needs`` looks at, were lost or erased since."""
    if any(moment <= won_at for need, moment in holder.player.doubts.items() if need in needs):
        return KeptBecause.PLAYS_LOST
    erased_at = past.erased_at if Need.OTHERS in needs else holder.erased_at
    return KeptBecause.PLAYS_ERASED if erased_at and won_at < erased_at and not _ON_PLAYS.isdisjoint(needs) else None


def taken(trophy: Trophy, holder: Holder, progress: Progress) -> Taken:
    return _goes(trophy, holder, progress.toward(trophy.threshold), TAKEN_BECAUSE[trophy.rule])


def _goes(trophy: Trophy, holder: Holder, found: int, because: TakenBecause, today: int | None = None) -> Taken:
    # Those earned by holding others go for what they lose: one that only asks for more stays (``_standing``).
    was_enough = trophy.rule not in STANDING and 0 < holder.won_with.get(trophy.id, 0) <= found
    reason = TakenBecause.MORE_IS_ASKED if was_enough else because
    return Taken(trophy.id, found, trophy.threshold, reason, holder.paid.get(trophy.id, 0), today)


def settle(question: InQuestion, holder: Holder, careful: Careful) -> Outcome:
    """The last word on one in question: a doubt keeps it."""
    trophy = question.trophy
    if careful.may_give(trophy.rule, trophy.threshold, question.won_at):
        return Kept(trophy.id, KeptBecause.MAY_HAVE_COUNTED)
    because = _because(question, holder.player)
    if because in _OF_THE_PAST:
        return _goes(trophy, holder, int(careful.most(trophy.rule, question.won_at)), because, question.found)
    return _goes(trophy, holder, question.found, because)


def _because(question: InQuestion, player: Player) -> TakenBecause:
    """Of the trophies of a day, that of Christmas says which one it was: won on it, its film had only been begun."""
    of_the_day = RULES[question.trophy.rule].on_day
    on_the_day = of_the_day is not None and of_the_day(player.on_clock(question.won_at))
    return TakenBecause.CONDITION_NOT_MET if on_the_day else TAKEN_BECAUSE[question.trophy.rule]
