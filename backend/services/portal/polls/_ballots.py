"""The answers to an anonymous poll: the only module that reads or writes ``Poll.ballots``.

The server keeps on one side that a member answered, on the other a bundle of answers with no name.
Only the key drawn by the device that answered leads from one to the other. It comes with each
request, and is never kept nor logged.

The bundle is one value, sorted by a tag nobody chooses: neither its order nor the transaction that
wrote it says who wrote what.
"""
import hashlib
from collections.abc import Callable

from models.portal.poll import Poll

_TAG = "tag"
_TAG_CHARS = 32


def _digest(purpose: str, key: str, poll_id: int, user_id: int) -> str:
    return hashlib.sha256(f"{purpose}|{key}|{poll_id}|{user_id}".encode()).hexdigest()


def proof_of(key: str, poll_id: int, user_id: int) -> str:
    """What the row of a member keeps of their key. Never made from the answer: it would change with
    it, and two backups would then say who changed their mind."""
    return _digest("proof", key, poll_id, user_id)


def _tag_of(key: str, poll_id: int, user_id: int) -> str:
    return _digest("ballot", key, poll_id, user_id)[:_TAG_CHARS]


def put_ballot(poll: Poll, user_id: int, key: str, answer: dict) -> None:
    """Add the answer of a member, or replace the one this same key gave. The caller holds the poll."""
    tag = _tag_of(key, poll.id, user_id)
    others = [ballot for ballot in poll.ballots if ballot[_TAG] != tag]
    # A new list: a JSON value changed in place would not be written.
    poll.ballots = sorted([*others, {**answer, _TAG: tag}], key=lambda ballot: ballot[_TAG])


def ballot_of(poll: Poll, user_id: int, key: str) -> dict | None:
    """The answer this key gave, or nothing once an administrator removed it."""
    tag = _tag_of(key, poll.id, user_id)
    return next((_without_tag(ballot) for ballot in poll.ballots if ballot[_TAG] == tag), None)


def nameless_answers(poll: Poll) -> list[dict]:
    """Every answer, with nothing that leads back to its author."""
    return [_without_tag(ballot) for ballot in poll.ballots]


def rewrite_ballots(poll: Poll, change: Callable[[dict], dict | None]) -> bool:
    """Replace each answer by what ``change`` makes of it, or drop it. Returns whether any moved. The
    caller holds the poll."""
    kept = [
        {**answer, _TAG: ballot[_TAG]} for ballot in poll.ballots if (answer := change(_without_tag(ballot))) is not None
    ]
    moved = kept != poll.ballots
    poll.ballots = kept
    return moved


def _without_tag(ballot: dict) -> dict:
    return {key: value for key, value in ballot.items() if key != _TAG}
