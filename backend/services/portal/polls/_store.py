"""Asking, correcting, closing and deleting a poll. The caller commits, with its trace."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_OPEN_POLLS
from constants.polls import (
    DESCRIPTION_MAX_CHARS,
    MAX_OPEN_POLLS,
    MIN_OPTIONS,
    OPTION_MAX_CHARS,
    POLL_ALREADY_OPEN,
    POLL_CHANGED,
    POLL_HAS_ANSWERS,
    POLL_INVALID_OPTIONS,
    POLL_INVALID_SETTINGS,
    POLL_OVER,
    POLL_QUESTION_MISSING,
    POLL_TOO_MANY_OPEN,
    QUESTION_MAX_CHARS,
)
from core.database import lock_until_commit
from models.portal.poll import Poll, PollAnswer

from ._bell import lines_of, retitle, take_back
from ._rules import PollRefused, is_open, locked_poll
from ._settle import settle_polls
from ._text import clean_line, clean_text


def _checked_content(asked: dict) -> dict:
    """What the members read, as it will be kept. No option at all makes a poll they answer in writing."""
    question = clean_line(asked["question"], QUESTION_MAX_CHARS)
    if not question:
        raise PollRefused(POLL_QUESTION_MISSING)
    options = [clean_line(option, OPTION_MAX_CHARS) for option in asked["options"]]
    if options:
        told_apart = {option.casefold() for option in options}
        fits = len(options) >= MIN_OPTIONS and all(options) and len(told_apart) == len(options)
    else:
        fits = asked["free_text"] and not asked["multiple"]
    if not fits:
        raise PollRefused(POLL_INVALID_OPTIONS)
    return {
        "question": question,
        "description": clean_text(asked["description"], DESCRIPTION_MAX_CHARS) or None,
        "options": options,
        "free_text": asked["free_text"],
        "multiple": asked["multiple"],
    }


def _checked_settings(asked: dict) -> dict:
    """What cannot change once the poll is out. The names and the result are nothing to show when
    the answers are hidden, nor the names when nobody knows them."""
    settings = {key: asked[key] for key in ("anonymous", "results_visible", "names_visible", "audience", "result_days")}
    names_without_answers = settings["names_visible"] and (settings["anonymous"] or not settings["results_visible"])
    if names_without_answers or (settings["result_days"] and not settings["results_visible"]):
        raise PollRefused(POLL_INVALID_SETTINGS)
    return settings


async def create_poll(db: AsyncSession, author_id: int, asked: dict) -> Poll:
    """Open from now on. The same question already asked to the same people is refused: a creation
    sent again after a lost answer would be announced twice."""
    content, settings = _checked_content(asked), _checked_settings(asked)
    await lock_until_commit(db, LOCK_OPEN_POLLS)
    now = datetime.now(UTC)
    still_open = (await db.execute(select(Poll.question, Poll.audience).where(Poll.ends_at > now))).all()
    same = (content["question"].casefold(), settings["audience"])
    if any((question.casefold(), audience) == same for question, audience in still_open):
        raise PollRefused(POLL_ALREADY_OPEN)
    if len(still_open) >= MAX_OPEN_POLLS:
        raise PollRefused(POLL_TOO_MANY_OPEN)
    poll = Poll(
        author_id=author_id, **content, **settings, created_at=now, ends_at=now + timedelta(hours=asked["hours"]),
    )
    db.add(poll)
    await db.flush()
    return poll


async def correct_poll(db: AsyncSession, poll_id: int, revision: int, asked: dict) -> tuple[Poll, bool]:
    """As long as nobody answered, and for whoever read the ``revision`` in place. Returns the poll,
    and whether this changed it: the same correction sent again changes nothing."""
    content = _checked_content(asked)
    poll = await locked_poll(db, poll_id)
    if not is_open(poll):
        raise PollRefused(POLL_OVER)
    if bool(content["options"]) != bool(poll.options):
        raise PollRefused(POLL_INVALID_OPTIONS)
    if all(getattr(poll, key) == value for key, value in content.items()):
        return poll, False
    if await db.scalar(select(PollAnswer.id).where(PollAnswer.poll_id == poll_id).limit(1)):
        raise PollRefused(POLL_HAS_ANSWERS)
    if poll.revision != revision:
        raise PollRefused(POLL_CHANGED)
    if poll.question != content["question"]:
        await retitle(db, await lines_of(db, poll_id), content["question"])
    for key, value in content.items():
        setattr(poll, key, value)
    poll.revision += 1
    return poll, True


async def close_poll(db: AsyncSession, poll_id: int, *, quietly: bool = False) -> tuple[Poll, bool]:
    """For good. One already over keeps its end, which the result is shown from. ``quietly``: nobody
    hears of that result, and whoever did has its line taken back."""
    poll, now = await locked_poll(db, poll_id), datetime.now(UTC)
    was_open = is_open(poll, now)
    if was_open:
        poll.ends_at = now
    if quietly:
        # Along with its end: written twice by one transaction, a poll holds its author too, whose
        # account being deleted would be waiting for the poll.
        poll.end_announced_at = poll.end_announced_at or now
    if was_open or quietly:
        await take_back(db, await lines_of(db, poll_id))
    return poll, was_open


async def delete_poll(db: AsyncSession, poll_id: int) -> str:
    """With its answers, once their XP is paid. Closed first, and that is committed: nobody answers any
    more nor hears of its result, and one cut short stays closed, to be deleted again. Returns the
    question, for the trace."""
    await close_poll(db, poll_id, quietly=True)
    await db.commit()
    await settle_polls(db, poll_id)
    poll = await locked_poll(db, poll_id)
    await take_back(db, await lines_of(db, poll_id))  # those somebody held the first time
    await db.delete(poll)
    return poll.question
