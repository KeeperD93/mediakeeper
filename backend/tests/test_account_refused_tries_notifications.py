"""The owner of an account is told when sign-ins to it were refused: at the block
that already existed, and in a way that tells a guesser nothing."""
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import delete, update

from constants.notifications import NOTIF_SIGN_IN_REFUSED
from core.rate_limit import limiter
from models.portal.event import MKNotification
from models.security import SecurityAttempt, SecurityBlock
from services.portal.account_notifications import (
    REFUSED_TRIES_QUIET,
    tell_of_refused_tries,
)
from services.security import FAIL_BLOCK_THRESHOLD, record_failure
from tests._detached_notices_helpers import let_them_run, settle, told
from tests._signin_media_server_helpers import (
    ACCEPTED,
    WRONG,
    add_member,
    media_server,
    sign_in,
)

REFUSED = httpx.Response(401)


@pytest.fixture
async def member(db_session, monkeypatch):
    let_them_run(db_session, monkeypatch)
    return await add_member(db_session, "member-a", emby_id="emby-id-a")


async def _wrong_tries(client, times: int, *, name: str = "member-a"):
    with media_server(REFUSED):
        answers = [await sign_in(client, name, WRONG) for _ in range(times)]
        await settle()
    return answers


@pytest.mark.asyncio
async def test_the_owner_hears_about_it_when_the_block_falls_not_before(client, db_session, member):
    await _wrong_tries(client, FAIL_BLOCK_THRESHOLD - 1)
    assert await told(db_session, NOTIF_SIGN_IN_REFUSED) == []

    await _wrong_tries(client, 1)

    rows = await told(db_session, NOTIF_SIGN_IN_REFUSED)
    # Nothing but the fact: no address, no name, no count.
    assert [(n.user_id, n.payload) for n in rows] == [(member.id, {})]


@pytest.mark.asyncio
async def test_a_name_with_no_account_answers_the_same_and_tells_nobody(client, db_session, member):
    owned = await _wrong_tries(client, FAIL_BLOCK_THRESHOLD)
    # Lifted: the address got blocked too, and would refuse the second name first.
    await db_session.execute(delete(SecurityBlock))
    await db_session.execute(delete(SecurityAttempt))
    await db_session.commit()
    limiter.reset()
    nobody = await _wrong_tries(client, FAIL_BLOCK_THRESHOLD, name="nobody")

    assert [(r.status_code, r.json()) for r in owned] == [(r.status_code, r.json()) for r in nobody]
    assert len(await told(db_session, NOTIF_SIGN_IN_REFUSED)) == 1


@pytest.mark.asyncio
async def test_one_wrong_password_each_on_several_names_tells_nobody(client, db_session, member):
    """The address gets blocked, but no account in particular was gone after."""
    for name in ("member-a", "member-b", "member-c"):
        await _wrong_tries(client, 1, name=name)

    assert await told(db_session, NOTIF_SIGN_IN_REFUSED) == []


@pytest.mark.asyncio
async def test_the_right_password_after_a_slip_tells_nobody(client, db_session, member):
    await _wrong_tries(client, FAIL_BLOCK_THRESHOLD - 1)
    with media_server(ACCEPTED):
        assert (await sign_in(client)).status_code == 200
    await _wrong_tries(client, 1)

    assert await told(db_session, NOTIF_SIGN_IN_REFUSED) == []


@pytest.mark.asyncio
async def test_an_attack_that_goes_on_is_told_once_a_day(db_session, member):
    assert await tell_of_refused_tries(db_session, "member-a") is True
    assert await tell_of_refused_tries(db_session, "member-a") is False

    row = (await told(db_session, NOTIF_SIGN_IN_REFUSED))[0]
    await db_session.execute(
        update(MKNotification)
        .where(MKNotification.id == row.id)
        .values(created_at=row.created_at - REFUSED_TRIES_QUIET - timedelta(minutes=1))
    )
    await db_session.commit()

    assert await tell_of_refused_tries(db_session, "member-a") is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("username", "typed"),
    # An accented capital, which not every database lower-cases, and an accent
    # written as a letter then its mark.
    [("\u00c9lodie", "\u00c9lodie"), ("ZO\u00cb", "zo\u00eb"), ("ren\u00e9", "rene\u0301")],
)
async def test_an_owner_is_found_whatever_the_letters_of_the_name(
    client, db_session, monkeypatch, username, typed
):
    let_them_run(db_session, monkeypatch)
    member = await add_member(db_session, username, emby_id="emby-id-b")

    await _wrong_tries(client, FAIL_BLOCK_THRESHOLD, name=typed)

    assert [n.user_id for n in await told(db_session, NOTIF_SIGN_IN_REFUSED)] == [member.id]


@pytest.mark.asyncio
async def test_an_account_the_media_server_renamed_is_found_by_the_name_it_signs_in_with(
    client, db_session, member
):
    """It keeps its first name here, which nobody types any more."""
    with media_server(ACCEPTED):
        assert (await sign_in(client, "new-name")).status_code == 200
        await settle()
    limiter.reset()

    await _wrong_tries(client, FAIL_BLOCK_THRESHOLD, name="new-name")

    assert [n.user_id for n in await told(db_session, NOTIF_SIGN_IN_REFUSED)] == [member.id]


@pytest.mark.asyncio
@pytest.mark.parametrize("renamed_first", [True, False], ids=["given-up", "taken-over"])
async def test_a_name_that_changed_hands_tells_whoever_it_opens(
    client, db_session, member, renamed_first
):
    """The media server knew the member as "new-name" either before that name went to an
    account of its own, or after that account was renamed there in its turn."""
    if not renamed_first:
        other = await add_member(db_session, "new-name", emby_id="emby-id-b")
    with media_server(ACCEPTED):
        assert (await sign_in(client, "new-name")).status_code == 200
        await settle()
    limiter.reset()
    if renamed_first:
        other = await add_member(db_session, "new-name", emby_id="emby-id-b")

    await _wrong_tries(client, FAIL_BLOCK_THRESHOLD, name="new-name")

    # Nothing here says that the second one was renamed: better two told than none.
    assert {n.user_id for n in await told(db_session, NOTIF_SIGN_IN_REFUSED)} == (
        {other.id} if renamed_first else {member.id, other.id}
    )


@pytest.mark.asyncio
async def test_a_closed_account_is_told_nothing(db_session, make_user):
    closed = await make_user("alice")
    closed.is_active = False
    await db_session.commit()

    assert await tell_of_refused_tries(db_session, "alice") is False


@pytest.mark.asyncio
async def test_the_log_says_when_the_name_gets_blocked(db_session):
    blocked = [
        await record_failure(db_session, f"198.51.100.{i}", "member-a", "portal")
        for i in range(FAIL_BLOCK_THRESHOLD)
    ]

    assert blocked == [False] * (FAIL_BLOCK_THRESHOLD - 1) + [True]
