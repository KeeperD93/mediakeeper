"""What a poll shows, and to whom.

The numbers are counted from the answers at each reading: nothing to keep in step with them. A list
never holds a name nor a text: those are asked for one answer at a time (``read_answers``).
"""
from collections import Counter
from datetime import UTC, datetime, tzinfo

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from constants.polls import (
    ANSWERS_PER_PAGE,
    MAX_RESULTS_SHOWN,
    POLL_NOT_FOUND,
)
from constants.xp_actions import POLL_ANSWERED_XP_ACTION
from core.any_alphabet import folded
from core.pagination import build_cursor_response, decode_cursor
from models.portal.poll import Poll, PollAnswer
from models.portal.profile import UserProfile
from services.instance_time import get_instance_zone
from services.portal._display_name import public_display_name
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.xp import XP_TABLE, account_earns

from ._ballots import nameless_answers
from ._rules import (
    PollRefused,
    audiences_of,
    end_of,
    is_open,
    pays_at_once,
    pays_xp,
    place_to_write,
    result_on_show,
    result_was_shown,
)


async def answers_of(db: AsyncSession, polls: list[Poll]) -> dict[int, list[dict]]:
    """The answers of each poll, their author in ``user_id`` when it is not anonymous: the one source
    of the numbers, the names and the texts. The polls come with their ballots."""
    answers = {poll.id: nameless_answers(poll) if poll.anonymous else [] for poll in polls}
    rows = await db.execute(
        select(PollAnswer.poll_id, PollAnswer.user_id, PollAnswer.value).where(
            PollAnswer.poll_id.in_([poll.id for poll in polls if not poll.anonymous]), PollAnswer.value.is_not(None),
        )
    )
    for poll_id, user_id, value in rows:
        answers[poll_id].append({**value, "user_id": user_id})
    return answers


def _shows_names(poll: Poll, manages: bool) -> bool:
    """Those of an anonymous poll, to nobody. A poll that hides its answers cannot show its names."""
    return not poll.anonymous and (manages or poll.names_visible)


def described(poll: Poll, answers: list[dict], *, now: datetime, zone: tzinfo, manages: bool) -> dict:
    """A poll as its reader sees it. ``votes``: the count of each answer, the one to write last, or
    nothing when they are hidden from them. ``manages``: an administrator, from whom nothing is but
    the names of an anonymous poll."""
    counts = Counter(pick for answer in answers for pick in answer["picks"])
    votes = [counts[place] for place in range(len(poll.options) + poll.free_text)]
    shown, most, ends_at = manages or poll.results_visible, max(votes), end_of(poll)
    return {
        "id": poll.id,
        "question": poll.question,
        "description": poll.description,
        "options": poll.options,
        "free_text": poll.free_text,
        "multiple": poll.multiple,
        "anonymous": poll.anonymous,
        "results_visible": poll.results_visible,
        "names_visible": poll.names_visible,
        "revision": poll.revision,
        "open": is_open(poll, now),
        "ends_at": ends_at.isoformat(timespec="seconds"),
        # On the clock of the instance, without offset, shown as is to every reader.
        "ends_local": ends_at.astimezone(zone).replace(tzinfo=None).isoformat(timespec="seconds"),
        "voters": len(answers),
        "votes": votes if shown else None,
        # Every one of them in a tie. None ahead without a vote, nor when all there is to do is write.
        "leading": [place for place, count in enumerate(votes) if count == most] if shown and most and poll.options else [],
        "shows_names": _shows_names(poll, manages),
    }


def _reward(poll: Poll, answered: bool) -> dict | None:
    """What an open poll still brings a member who earns XP, before any running bonus, and whether it
    comes at the end only."""
    at_once = pays_at_once(poll)
    if not pays_xp(poll) or (at_once and answered):
        return None
    return {"xp": XP_TABLE[POLL_ANSWERED_XP_ACTION], "at_end": not at_once}


async def list_polls(db: AsyncSession, user_id: int, role: str) -> list[dict]:
    """The polls of a member: those left to answer, those answered, then the latest results."""
    now = datetime.now(UTC)
    asked = select(Poll).where(Poll.audience.in_(audiences_of(role))).options(undefer(Poll.ballots))
    still_open = await db.scalars(asked.where(Poll.ends_at > now).order_by(Poll.ends_at, Poll.id))
    over = await db.scalars(
        asked.where(result_on_show(now)).order_by(Poll.ends_at.desc(), Poll.id.desc()).limit(MAX_RESULTS_SHOWN)
    )
    polls = [*still_open, *over]
    if not polls:
        return []
    answers, zone = await answers_of(db, polls), await get_instance_zone(db)
    earns = await account_earns(db, user_id)
    own = dict((await db.execute(
        select(PollAnswer.poll_id, PollAnswer.value)
        .where(PollAnswer.user_id == user_id, PollAnswer.poll_id.in_([poll.id for poll in polls]))
    )).tuples().all())
    items = []
    for poll in polls:
        item = described(poll, answers[poll.id], now=now, zone=zone, manages=role == ROLE_ADMIN)
        # Who answered an anonymous poll is forgotten once it is over: never told, whether or not the
        # task that forgets came by. ``answer``: empty for these, and once an administrator removed it.
        item["answered"] = poll.id in own and (item["open"] or not poll.anonymous)
        item["answer"] = own.get(poll.id)
        item["reward"] = _reward(poll, item["answered"]) if earns and item["open"] else None
        items.append(item)
    return sorted(items, key=lambda item: (not item["open"], item["open"] and item["answered"]))


async def list_past_polls(db: AsyncSession, role: str, cursor: str | None, limit: int) -> dict:
    """The results the members of this role were shown, the last asked first. Numbers alone: no name
    nor text, from any poll and for any reader."""
    now = datetime.now(UTC)
    theirs = (Poll.audience.in_(audiences_of(role)), result_was_shown(now))
    query = select(Poll).where(*theirs).options(undefer(Poll.ballots)).order_by(Poll.id.desc()).limit(limit)
    if cursor and (after := (decode_cursor(cursor) or {}).get("id")):
        query = query.where(Poll.id < after)
    polls = list(await db.scalars(query))
    total = await db.scalar(select(func.count(Poll.id)).where(*theirs))
    answers, zone = await answers_of(db, polls), await get_instance_zone(db)
    items = [
        {**described(poll, answers[poll.id], now=now, zone=zone, manages=False), "shows_names": False} for poll in polls
    ]
    return build_cursor_response(items, total or 0, limit)


async def _names_of(db: AsyncSession, user_ids: set[int], lang: str) -> dict[int, str]:
    """The name the others see, never the one they sign in with. Without the deleted accounts."""
    rows = await db.execute(
        select(UserProfile.user_id, UserProfile.display_name, UserProfile.display_name_must_set)
        .where(UserProfile.user_id.in_(user_ids), UserProfile.deleted_at.is_(None))
    )
    return {user_id: public_display_name(name, must_set, user_id, lang) for user_id, name, must_set in rows}


async def read_answers(db: AsyncSession, role: str, poll_id: int, pick: int, *, page: int, lang: str) -> dict:
    """What unfolds under one answer: the names, the texts, or both. ``name`` is empty for a deleted
    account. Sorted by what can be read: the order says nothing of who came first, nor of a hidden name."""
    now, manages = datetime.now(UTC), role == ROLE_ADMIN
    readable = select(Poll).where(Poll.id == poll_id).options(undefer(Poll.ballots))
    if not manages:
        readable = readable.where(
            Poll.audience.in_(audiences_of(role)),
            or_(and_(Poll.ends_at > now, Poll.results_visible), result_on_show(now)),
        )
    poll = await db.scalar(readable)
    if poll is None:
        raise PollRefused(POLL_NOT_FOUND)
    named = _shows_names(poll, manages)
    written = pick == place_to_write(poll)
    if not (written or (named and pick < len(poll.options))):
        raise PollRefused(POLL_NOT_FOUND)

    chosen = [answer for answer in (await answers_of(db, [poll]))[poll.id] if pick in answer["picks"]]
    names = await _names_of(db, {answer["user_id"] for answer in chosen}, lang) if named else {}
    items = [
        ({"name": names.get(answer["user_id"])} if named else {}) | ({"text": answer["text"]} if written else {})
        for answer in chosen
    ]
    items.sort(key=_alphabetical_place)
    start = (page - 1) * ANSWERS_PER_PAGE
    return {"total": len(items), "items": items[start:start + ANSWERS_PER_PAGE]}


def _alphabetical_place(item: dict) -> tuple:
    name, text = item.get("name"), item.get("text") or ""
    return name is None, folded(name or ""), name or "", folded(text), text
