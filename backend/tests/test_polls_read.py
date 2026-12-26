"""What the members see of a poll, of its votes, and of who gave them."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from core.datetimes import assume_utc
from models.portal.poll import PollAnswer
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal._pseudo_words import generate_pseudo
from services.settings import set_setting
from tests._polls_helpers import (
    NAMED,
    POLLS,
    add_poll,
    answered,
    signed_in,
    stored_poll,
)
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio
OVER = {"ends_in": timedelta(hours=-1)}


@pytest.fixture
async def people(client, db_session) -> dict[str, int]:
    """Two members who answer, then one reader of each kind."""
    roles = {"alice": "viewer", "bob": "viewer", "carol": "viewer", "momo": "moderator", "ada": "admin"}
    return {name: (await make_portal_user(db_session, username=name, display_name=name.title(), role=role))[0].id for name, role in roles.items()}


async def _listed(client, name: str) -> list[dict]:
    answer = await signed_in(client, name).get(POLLS)
    assert answer.status_code == 200
    return answer.json()["items"]


async def _unfolded(client, name: str, poll_id: int, pick: int, **query) -> list[dict] | int:
    answer = await signed_in(client, name).get(f"{POLLS}/{poll_id}/answers", params={"pick": pick, **query})
    return answer.json()["items"] if answer.status_code == 200 else answer.status_code


async def test_nothing_shows_without_a_session(client, db_session):
    poll_id = await add_poll(db_session)
    assert (await client.get(POLLS)).status_code == 401
    assert (await client.get(f"{POLLS}/{poll_id}/answers", params={"pick": 0})).status_code == 401


@pytest.mark.parametrize(("audience", "listing", "unfolding"), [
    ("everyone", {"carol", "momo", "ada"}, {"carol", "momo", "ada"}),
    ("staff", {"momo", "ada"}, {"momo", "ada"}),
    ("moderators", {"momo"}, {"momo", "ada"}),  # an administrator runs it from the news tab
    ("admins", {"ada"}, {"ada"}),
])
async def test_a_poll_shows_to_those_it_asks(client, db_session, people, audience, listing, unfolding):
    poll_id = await add_poll(db_session, audience=audience, **NAMED)
    readers = ("carol", "momo", "ada")
    assert {name for name in readers if await _listed(client, name)} == listing
    assert {name for name in readers if await _unfolded(client, name, poll_id, 0) != 404} == unfolding


@pytest.mark.parametrize(("settings", "votes", "names"), [
    ({"anonymous": True}, {"carol", "momo", "ada"}, set()),
    ({"anonymous": True, "results_visible": False, "result_days": None}, {"ada"}, set()),
    (NAMED, {"carol", "momo", "ada"}, {"carol", "momo", "ada"}),
    ({"anonymous": False}, {"carol", "momo", "ada"}, {"ada"}),
    ({"anonymous": False, "results_visible": False, "result_days": None}, {"ada"}, {"ada"}),
])
async def test_who_sees_the_votes_and_who_sees_the_names(client, db_session, people, settings, votes, names):
    """Before having answered: nobody here did."""
    poll_id = await add_poll(db_session, **settings)
    key = {} if settings["anonymous"] else {"key": None}
    await answered(client, "alice", poll_id, [0], **key)
    for reader in ("carol", "momo", "ada"):
        [poll] = await _listed(client, reader)
        assert (poll["voters"], poll["answered"]) == (1, False)
        assert (poll["votes"], poll["leading"]) == (([1, 0], [0]) if reader in votes else (None, []))
        assert poll["shows_names"] is (reader in names)
        assert await _unfolded(client, reader, poll_id, 0) == ([{"name": "Alice"}] if reader in names else 404)
        assert "Alice" not in str(poll)


@pytest.mark.parametrize(("settings", "readers", "seen"), [
    ({"anonymous": True}, {"carol", "momo", "ada"}, {"text": "A western"}),
    (NAMED, {"carol", "momo", "ada"}, {"name": "Alice", "text": "A western"}),
    ({"anonymous": False}, {"carol", "momo"}, {"text": "A western"}),
    ({"anonymous": False}, {"ada"}, {"name": "Alice", "text": "A western"}),
    ({"anonymous": True, "results_visible": False, "result_days": None}, {"ada"}, {"text": "A western"}),
    ({"anonymous": True, "results_visible": False, "result_days": None}, {"carol", "momo"}, None),
])
async def test_who_reads_what_was_written(client, db_session, people, settings, readers, seen):
    written = {
        "or else": await add_poll(db_session, free_text=True, **settings),
        "only": await add_poll(db_session, question="Your favourite?", options=[], free_text=True, **settings),
    }
    key = {} if settings["anonymous"] else {"key": None}
    for poll_id, place in ((written["or else"], 2), (written["only"], 0)):
        await answered(client, "alice", poll_id, [place], text="A western", **key)
        for reader in readers:
            assert await _unfolded(client, reader, poll_id, place) == ([seen] if seen else 404)
            assert await _unfolded(client, reader, poll_id, place + 1) == 404
            assert "A western" not in str(await _listed(client, reader))


async def test_every_answer_ahead_is_named_and_none_without_a_vote(client, db_session, people):
    poll_id = await add_poll(db_session, options=["A", "B", "C"], free_text=True, multiple=True)
    [poll] = await _listed(client, "carol")
    assert (poll["votes"], poll["leading"], poll["voters"]) == ([0, 0, 0, 0], [], 0)

    await answered(client, "alice", poll_id, [0, 3], text="A western")
    await answered(client, "bob", poll_id, [0, 1, 3], text="A western")
    [poll] = await _listed(client, "carol")
    assert (poll["votes"], poll["leading"], poll["voters"]) == ([2, 1, 0, 2], [0, 3], 2)

    only_written = await add_poll(db_session, question="Your favourite?", options=[], free_text=True)
    await answered(client, "alice", only_written, [0], text="A western")
    assert [(poll["votes"], poll["leading"]) for poll in await _listed(client, "carol") if poll["id"] == only_written] == [([1], [])]


async def test_a_member_finds_their_own_answer_again(client, db_session, people):
    named, anonymous = await add_poll(db_session, **NAMED), await add_poll(db_session, question="Another?")
    await answered(client, "alice", named, [1], key=None)
    await answered(client, "alice", anonymous, [1])

    # An anonymous poll only says that they answered: their device asks for the rest with its key.
    assert {poll["id"]: (poll["answered"], poll["answer"]) for poll in await _listed(client, "alice")} == {
        named: (True, {"picks": [1]}), anonymous: (True, None),
    }
    assert {poll["answered"] for poll in await _listed(client, "bob")} == {False}


async def test_what_is_left_to_answer_comes_first_and_three_results_at_most_come_last(client, db_session, people):
    results = [await add_poll(db_session, question=f"Over {n}", ends_in=-timedelta(hours=n)) for n in range(1, 5)]
    done = await add_poll(db_session, question="Done", ends_in=timedelta(hours=1))
    late = await add_poll(db_session, question="Late", ends_in=timedelta(hours=9))
    soon = await add_poll(db_session, question="Soon", ends_in=timedelta(hours=5))
    await answered(client, "alice", done, [0])

    listed = await _listed(client, "alice")
    assert [poll["id"] for poll in listed] == [soon, late, done, *results[:3]]
    assert [poll["open"] for poll in listed] == [True] * 3 + [False] * 3


@pytest.mark.parametrize(("settings", "shown"), [
    ({"result_days": 1, "ends_in": -timedelta(hours=23)}, True),
    ({"result_days": 1, "ends_in": -timedelta(hours=25)}, False),
    ({"result_days": 30, "ends_in": -timedelta(days=29)}, True),
    ({"result_days": None, **OVER}, False),
    ({"result_days": None, "results_visible": False, "names_visible": False, **OVER}, False),
])
async def test_a_result_shows_for_the_time_the_administrator_chose(client, db_session, people, settings, shown):
    poll_id = await add_poll(db_session, **NAMED | settings)
    db_session.add(PollAnswer(poll_id=poll_id, user_id=people["alice"], value={"picks": [0]}))
    await db_session.commit()
    assert [poll["votes"] for poll in await _listed(client, "carol")] == [[1, 0]] * shown
    assert await _unfolded(client, "carol", poll_id, 0) == ([{"name": "Alice"}] if shown else 404)
    assert await _unfolded(client, "ada", poll_id, 0) == [{"name": "Alice"}]


async def test_an_anonymous_poll_that_is_over_no_longer_says_who_answered(client, db_session, people):
    poll_id = await add_poll(db_session, **OVER)
    db_session.add(PollAnswer(poll_id=poll_id, user_id=people["alice"], proof="x" * 64))
    await db_session.commit()
    assert [poll["answered"] for poll in await _listed(client, "alice")] == [False]


async def test_the_end_is_told_on_the_clock_of_the_instance(client, db_session, people):
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Pacific/Kiritimati")
    poll_id = await add_poll(db_session)
    [poll] = await _listed(client, "alice")
    ends_at = assume_utc((await stored_poll(db_session, poll_id)).ends_at).replace(microsecond=0)
    assert poll["ends_at"] == ends_at.isoformat()
    assert poll["ends_local"] == (ends_at + timedelta(hours=14)).replace(tzinfo=None).isoformat()


async def test_the_names_are_those_the_others_see_in_order_and_by_pages(client, db_session, people):
    poll_id = await add_poll(db_session, **NAMED)
    for number, name in enumerate(["Zoé", "émile", "Eva", *(f"Member {n:02}" for n in range(20))]):
        user, _ = await make_portal_user(db_session, username=f"login{number}", display_name=name)
        db_session.add(PollAnswer(poll_id=poll_id, user_id=user.id, value={"picks": [0]}))
    db_session.add(PollAnswer(poll_id=poll_id, user_id=people["alice"], value={"picks": [0]}))
    db_session.add(PollAnswer(poll_id=poll_id, user_id=None, value={"picks": [0]}))
    # Bob never chose a name: what is stored is the one he signs in with.
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == people["bob"]).values(display_name="login-bob", display_name_must_set=True))
    db_session.add(PollAnswer(poll_id=poll_id, user_id=people["bob"], value={"picks": [0]}))
    await db_session.commit()

    pages = [await _unfolded(client, "carol", poll_id, 0, page=page) for page in (1, 2, 3)]
    assert [len(page) for page in pages] == [20, 6, 0]
    names = [item["name"] for page in pages for item in page]
    pseudo = generate_pseudo(people["bob"], "fr")
    assert set(names) == {"Alice", "émile", "Eva", "Zoé", pseudo, None, *(f"Member {n:02}" for n in range(20))}
    assert [name for name in names if name in ("Alice", "émile", "Eva", "Zoé", None)] == ["Alice", "émile", "Eva", "Zoé", None]
    assert "login" not in str(pages)


async def test_a_name_made_up_for_somebody_is_in_the_language_of_the_reader(client, db_session, people):
    poll_id = await add_poll(db_session, **NAMED)
    await answered(client, "bob", poll_id, [0], key=None)
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == people["bob"]).values(display_name_must_set=True))
    await db_session.commit()
    made_up = {lang: generate_pseudo(people["bob"], lang) for lang in ("fr", "en")}
    assert made_up["fr"] != made_up["en"]
    signed_in(client, "carol")
    for lang, name in made_up.items():
        answer = await client.get(f"{POLLS}/{poll_id}/answers", params={"pick": 0}, headers={"X-MK-Locale": lang})
        assert answer.json()["items"] == [{"name": name}]


async def test_an_account_on_its_way_out_no_longer_shows_its_name(client, db_session, people):
    poll_id = await add_poll(db_session, **NAMED)
    await answered(client, "alice", poll_id, [0], key=None)
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == people["alice"]).values(deleted_at=datetime.now(UTC)))
    await db_session.commit()
    assert await _unfolded(client, "carol", poll_id, 0) == [{"name": None}]


async def test_a_deleted_account_keeps_its_voice_without_its_name(client, db_session, people):
    poll_id = await add_poll(db_session, free_text=True, **NAMED)
    await answered(client, "alice", poll_id, [2], text="A western", key=None)
    await db_session.delete(await db_session.scalar(select(User).where(User.id == people["alice"])))
    await db_session.commit()
    assert await _unfolded(client, "carol", poll_id, 2) == [{"name": None, "text": "A western"}]


async def test_the_order_of_the_texts_says_nothing_of_the_names_kept_from_the_reader(client, db_session, people):
    poll_id = await add_poll(db_session, options=[], free_text=True, anonymous=False)
    for name, words in (("alice", "Zebra"), ("bob", "élan"), ("momo", "Fox")):
        await answered(client, name, poll_id, [0], text=words, key=None)
    assert [item["text"] for item in await _unfolded(client, "carol", poll_id, 0)] == ["élan", "Fox", "Zebra"]
    assert [item["name"] for item in await _unfolded(client, "ada", poll_id, 0)] == ["Alice", "Bob", "Momo"]


async def test_a_household_behind_one_address_reads_the_polls_as_often_as_anybody(client, db_session, people):
    await add_poll(db_session)
    names = ("alice", "bob", "carol")
    for _ in range(50):
        assert [(await signed_in(client, name).get(POLLS)).status_code for name in names] == [200] * 3
    said = [(await signed_in(client, "alice").get(POLLS)).status_code for _ in range(11)]
    assert (said[:10], said[10]) == ([200] * 10, 429)
    assert (await signed_in(client, "bob").get(POLLS)).status_code == 200


@pytest.mark.parametrize("query", [{"pick": -1}, {"pick": 11}, {"pick": 0, "page": 0}, {}])
async def test_a_question_that_makes_no_sense_is_refused(client, db_session, people, query):
    poll_id = await add_poll(db_session)
    assert (await signed_in(client, "carol").get(f"{POLLS}/{poll_id}/answers", params=query)).status_code == 422
