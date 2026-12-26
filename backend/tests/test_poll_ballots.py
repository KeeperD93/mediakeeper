"""The bundle of an anonymous poll: what it keeps, and what it gives away to whoever reads the base."""
import itertools
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import InvalidRequestError

from models.portal.poll import Poll
from services.portal.polls._ballots import (
    ballot_of,
    nameless_answers,
    proof_of,
    put_ballot,
)

ALICE, BOB, CAROL = 1, 2, 3
KEYS = {ALICE: "a" * 32, BOB: "b" * 32, CAROL: "c" * 32}


def _poll() -> Poll:
    return Poll(id=7, ballots=[])


def test_the_order_of_the_bundle_says_nothing_of_the_order_of_the_votes():
    bundles = []
    for order in itertools.permutations(KEYS):
        poll = _poll()
        for member in order:
            put_ballot(poll, member, KEYS[member], {"picks": [member]})
        bundles.append(poll.ballots)
    assert all(bundle == bundles[0] for bundle in bundles)
    assert len(bundles[0]) == 3


def test_a_member_changes_their_own_answer_and_nobody_elses():
    poll = _poll()
    put_ballot(poll, ALICE, KEYS[ALICE], {"picks": [0]})
    put_ballot(poll, BOB, KEYS[BOB], {"picks": [0]})
    put_ballot(poll, ALICE, KEYS[ALICE], {"picks": [1], "text": "A western"})
    # Carol with the key of Alice: the number of the account is part of the tag.
    put_ballot(poll, CAROL, KEYS[ALICE], {"picks": [2]})

    assert ballot_of(poll, ALICE, KEYS[ALICE]) == {"picks": [1], "text": "A western"}
    assert ballot_of(poll, BOB, KEYS[BOB]) == {"picks": [0]}
    assert ballot_of(poll, BOB, KEYS[ALICE]) is None
    assert len(nameless_answers(poll)) == 3


def test_the_proof_kept_with_the_name_leads_to_no_ballot():
    poll = _poll()
    put_ballot(poll, ALICE, KEYS[ALICE], {"picks": [0]})
    proof = proof_of(KEYS[ALICE], poll.id, ALICE)

    assert len(proof) == 64
    assert proof != proof_of(KEYS[ALICE], 8, ALICE)  # the same key on another poll cannot be told
    [ballot] = poll.ballots
    assert ballot["tag"] not in proof
    assert nameless_answers(poll) == [{"picks": [0]}]


async def test_a_poll_read_without_its_bundle_says_so_instead_of_loading_it(db_session):
    db_session.add(Poll(
        question="Test ?", options=["A", "B"], free_text=False, multiple=False, anonymous=True, results_visible=True,
        names_visible=False, audience="everyone", ends_at=datetime(2027, 1, 1, tzinfo=UTC),
    ))
    await db_session.commit()
    db_session.expunge_all()

    poll = await db_session.scalar(select(Poll))
    with pytest.raises(InvalidRequestError):
        _ = poll.ballots
