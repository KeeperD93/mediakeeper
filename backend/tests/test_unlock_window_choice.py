"""One choice for the bell, the phone and the "Trophy unlocked!" window."""
import pytest

from constants.notifications import (
    NOTIF_ACHIEVEMENT_UNLOCKED,
    NOTIF_LEVEL_UP,
    NOTIF_REQUEST_AVAILABLE,
)
from services.portal.achievements import check_all_achievements, seed_achievements
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._unlock_window_helpers import COUNT, SHOWN, due, owe, waiting

CHOICES = "/api/portal/notification-settings"


@pytest.fixture
async def alice(client, db_session) -> int:
    await seed_achievements(db_session)
    user, _ = await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    return user.id


async def _choose(client, **situations: bool) -> None:
    answer = await client.patch(CHOICES, json={"situations": situations})
    assert answer.status_code == 200, answer.text


async def _win(db, user_id: int, trophy: str) -> None:
    await owe(db, user_id, trophy)
    await check_all_achievements(db, user_id)


async def _names(client) -> list[str]:
    return [trophy["id"] for trophy in await waiting(client)]


async def test_a_trophy_won_while_it_is_off_never_comes_up_even_once_it_is_back_on(client, db_session, alice):
    await _choose(client, **{NOTIF_ACHIEVEMENT_UNLOCKED: False})
    await _win(db_session, alice, "movie_buff_1")
    assert (await client.get(COUNT)).json() == {"unread": 0, "unlocks": 0}

    await _choose(client, **{NOTIF_ACHIEVEMENT_UNLOCKED: True})
    await check_all_achievements(db_session, alice)

    assert (await client.get(COUNT)).json() == {"unread": 0, "unlocks": 0}
    assert await _names(client) == []
    # The next one is news again, on the bell and in the window.
    await _win(db_session, alice, "movie_buff_2")
    assert await _names(client) == ["movie_buff_2"]


async def test_a_trophy_given_while_it_is_off_and_not_checked_yet_never_comes_up_either(client, db_session, alice):
    """Given by an administrator, or by a check that broke before it told anybody."""
    await _choose(client, **{NOTIF_ACHIEVEMENT_UNLOCKED: False})
    await owe(db_session, alice, "movie_buff_1")
    await _choose(client, **{NOTIF_ACHIEVEMENT_UNLOCKED: True})

    await check_all_achievements(db_session, alice)

    assert (await client.get(COUNT)).json() == {"unread": 0, "unlocks": 0}


async def test_turning_it_off_closes_the_window_at_once_for_the_trophies_that_waited(client, db_session, alice):
    await _win(db_session, alice, "movie_buff_1")
    await _choose(client, **{NOTIF_ACHIEVEMENT_UNLOCKED: False})

    assert await _names(client) == []
    assert (await client.get(COUNT)).json()["unlocks"] == 0
    # A page that read them before the choice asks, and shows none.
    assert (await client.post(SHOWN, json={"achievement_ids": ["movie_buff_1"]})).json() == {"shown": []}

    await _choose(client, **{NOTIF_ACHIEVEMENT_UNLOCKED: True})
    assert await _names(client) == []
    assert await due(db_session, alice) == set()


@pytest.mark.parametrize("moved", [
    {NOTIF_REQUEST_AVAILABLE: False, NOTIF_LEVEL_UP: False},
    {NOTIF_ACHIEVEMENT_UNLOCKED: True},
], ids=["other lines", "already on"])
async def test_a_trophy_still_to_show_outlives_a_choice_that_is_not_its_own(client, db_session, alice, moved):
    await _win(db_session, alice, "movie_buff_1")

    await _choose(client, **moved)

    assert await _names(client) == ["movie_buff_1"]


async def test_the_choice_of_one_member_changes_nothing_for_another(client, db_session, alice):
    bob, _ = await make_portal_user(db_session, username="bob")
    await _win(db_session, bob.id, "movie_buff_1")

    await _choose(client, **{NOTIF_ACHIEVEMENT_UNLOCKED: False})
    await _choose(client, **{NOTIF_ACHIEVEMENT_UNLOCKED: True})

    assert await due(db_session, bob.id) == {"movie_buff_1"}
