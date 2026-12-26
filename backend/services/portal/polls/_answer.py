"""Answering a poll, and changing one's mind until it is over.

Nothing here writes to the log. The numbers are on show as they move: a line with a time, a member and
a poll would tell who voted for what.
"""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from constants.polls import (
    ANSWER_MAX_CHARS,
    POLL_ANSWERED_ELSEWHERE,
    POLL_CHANGED,
    POLL_INVALID_CHOICE,
    POLL_INVALID_KEY,
    POLL_NOT_FOUND,
    POLL_OVER,
    POLL_TEXT_MISSING,
    POLL_TEXT_NOT_FOUND,
)
from models.portal.event import MKNotification
from models.portal.poll import Poll, PollAnswer
from services.portal.xp import grant_poll_xp, locked_profile

from ._ballots import ballot_of, proof_of, put_ballot, rewrite_ballots
from ._bell import lines_of, take_back
from ._rules import (
    PollRefused,
    in_audience,
    is_open,
    locked_poll,
    pays_at_once,
    pays_xp,
    place_to_write,
)
from ._text import clean_text


def _checked_answer(poll: Poll, picks: list[int], raw_text: str | None) -> dict:
    """The answer as it will be kept."""
    chosen, writing = sorted(set(picks)), place_to_write(poll)
    offered = len(poll.options) + (writing is not None)
    if not chosen or chosen[0] < 0 or chosen[-1] >= offered or (len(chosen) > 1 and not poll.multiple):
        raise PollRefused(POLL_INVALID_CHOICE)
    text = clean_text(raw_text, ANSWER_MAX_CHARS)
    if writing not in chosen:
        if text:
            raise PollRefused(POLL_INVALID_CHOICE)
        return {"picks": chosen}
    if not text:
        raise PollRefused(POLL_TEXT_MISSING)
    return {"picks": chosen, "text": text}


async def answer_poll(
    db: AsyncSession, user_id: int, poll_id: int, *, revision: int, picks: list[int], text: str | None, key: str | None,
) -> int:
    """Keep the answer of a member, the only one they have, and commit. Returns the XP it paid, none
    when it waits for the end of the poll.

    The device sends what is wanted now, never what it was before: an answer sent twice, or changed
    after a lost reply, settles by itself. Members lock their profile first, like every XP writer and
    the deletion of an account: their own answers come one by one, so their row is made once.
    """
    profile = await locked_profile(db, user_id)
    poll = await locked_poll(db, poll_id)
    if profile is None or not in_audience(profile.role, poll.audience):
        raise PollRefused(POLL_NOT_FOUND)
    if not is_open(poll):
        raise PollRefused(POLL_OVER)
    if poll.revision != revision:
        raise PollRefused(POLL_CHANGED)
    answer = _checked_answer(poll, picks, text)
    if (key is not None) != poll.anonymous:
        raise PollRefused(POLL_INVALID_KEY)

    row = await db.scalar(select(PollAnswer).where(PollAnswer.poll_id == poll_id, PollAnswer.user_id == user_id))
    first = row is None
    if first:
        row = PollAnswer(poll_id=poll_id, user_id=user_id, xp_due=pays_xp(poll) and not pays_at_once(poll))
        db.add(row)
    if key is not None:
        proof = proof_of(key, poll_id, user_id)
        if first:
            row.proof = proof
        elif row.proof != proof:
            raise PollRefused(POLL_ANSWERED_ELSEWHERE)
        put_ballot(poll, user_id, key, answer)
    else:
        row.value = answer

    if first:  # nothing is asked of them any more
        await take_back(db, await lines_of(db, poll_id, MKNotification.user_id == user_id))
    xp = await grant_poll_xp(db, profile, datetime.now(UTC)) if first and pays_at_once(poll) else 0
    await db.commit()
    return xp


async def own_anonymous_answer(db: AsyncSession, user_id: int, role: str, poll_id: int, key: str) -> dict:
    """What this device answered: ``here`` when it is the one that did, ``answer`` empty once an
    administrator removed it. Read at once: apart, a vote in between would look like a removal."""
    found = (await db.execute(
        select(Poll, PollAnswer.proof)
        .outerjoin(PollAnswer, (PollAnswer.poll_id == Poll.id) & (PollAnswer.user_id == user_id))
        .where(Poll.id == poll_id).options(undefer(Poll.ballots))
    )).first()
    if found is None or not in_audience(role, found.Poll.audience):
        raise PollRefused(POLL_NOT_FOUND)
    if not found.Poll.anonymous:
        raise PollRefused(POLL_INVALID_KEY)
    here = found.proof == proof_of(key, poll_id, user_id)
    return {"here": here, "answer": ballot_of(found.Poll, user_id, key) if here else None}


async def remove_text(db: AsyncSession, poll_id: int, text: str) -> str:
    """Take out what somebody wrote, wherever it is written the same: the author of an anonymous one
    is not known. The other answers of the same members stay, and so does their XP. Returns the
    question, for the trace; the caller commits."""
    poll = await locked_poll(db, poll_id)

    def without_it(answer: dict) -> dict | None:
        if answer.get("text") != text:
            return answer
        others = [pick for pick in answer["picks"] if pick != place_to_write(poll)]
        return {"picks": others} if others else None

    if poll.anonymous:
        removed = rewrite_ballots(poll, without_it)
    else:
        removed = False
        answers = select(PollAnswer).where(PollAnswer.poll_id == poll_id, PollAnswer.value.is_not(None))
        for row in await db.scalars(answers):
            kept = without_it(row.value)
            if kept != row.value:
                row.value, removed = kept, True
    if not removed:
        raise PollRefused(POLL_TEXT_NOT_FOUND)
    return poll.question
