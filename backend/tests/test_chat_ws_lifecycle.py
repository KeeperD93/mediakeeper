"""Chat WebSocket lifecycle, end to end through the real handler.

Every open socket is watched for its whole life: closed at token expiry, or within
one recheck once the session is revoked or chat access removed, even when the
client never sends a frame. Also covers the handshake refusals, frames that arrive
once the socket is closed, frames the chat cannot read, and the account's socket
slot when the handshake fails. Synthetic users only.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
import pytest_asyncio
from sqlalchemy import func, select, update

import api.portal.chat as chat
from core import proxy
from core.proxy import parse_trusted_proxies
from core.security import ALGORITHM, MAX_TOKEN_LENGTH, SECRET_KEY
from models.portal.chat import ChatMessage
from models.user import User
from services.auth_sessions import close_sessions
from services.portal.maintenance import update_maintenance_settings
from services.security import create_block
from tests._chat_ws_helpers import (
    ChatPeer,
    chat_token,
    leave,
    open_socket,
    seed_lounge,
    update_profile,
    wait_until,
)
from tests._session_tokens import session_token


@pytest_asyncio.fixture
async def lounge(db_session, make_user, monkeypatch):
    return await seed_lounge(db_session, make_user, monkeypatch)


@pytest.mark.asyncio
async def test_listen_only_socket_is_closed_at_token_expiry(lounge):
    _, room = lounge
    token = chat_token("chatter_a", lasts=2)
    peer = ChatPeer(token, room.id)
    task = await open_socket(peer, room.id)
    assert peer.accepted
    await asyncio.wait_for(task, timeout=4)  # the client never sends a frame
    assert peer.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]
    # Not a recheck interval early: the socket lives until the token's exp.
    assert time.time() >= jwt.decode(token, options={"verify_signature": False})["exp"]
    assert room.id not in chat._ws_rooms


@pytest.mark.asyncio
async def test_listen_only_socket_is_closed_after_revocation(lounge, db_session, monkeypatch):
    users, room = lounge
    monkeypatch.setattr(chat, "WS_PERM_RECHECK_INTERVAL_SEC", 0.1)
    peer = ChatPeer(chat_token("chatter_a"), room.id)
    task = await open_socket(peer, room.id)
    await update_profile(db_session, users["chatter_a"].id, tokens_invalidated_at=datetime.now(timezone.utc))
    await asyncio.wait_for(task, timeout=2)
    assert peer.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", ["can_chat", "chat_enabled", "account_active"])
async def test_listen_only_socket_is_closed_when_chat_access_is_removed(
    lounge, db_session, monkeypatch, flag,
):
    users, room = lounge
    monkeypatch.setattr(chat, "WS_PERM_RECHECK_INTERVAL_SEC", 0.1)
    peer = ChatPeer(chat_token("chatter_a"), room.id)
    task = await open_socket(peer, room.id)
    await update_profile(db_session, users["chatter_a"].id, **{flag: False})
    await asyncio.wait_for(task, timeout=2)
    assert peer.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]


@pytest.mark.asyncio
async def test_healthy_socket_stays_open_across_rechecks(lounge, monkeypatch):
    _, room = lounge
    monkeypatch.setattr(chat, "WS_PERM_RECHECK_INTERVAL_SEC", 0.05)
    verdicts: list[bool] = []
    real_check = chat._ws_still_authorized

    async def _recorded(*args):
        verdicts.append(await real_check(*args))
        return verdicts[-1]

    monkeypatch.setattr(chat, "_ws_still_authorized", _recorded)
    peer = ChatPeer(chat_token("chatter_a"), room.id)
    task = await open_socket(peer, room.id)
    await wait_until(lambda: len(verdicts) >= 3)
    assert all(verdicts) and not task.done()
    assert peer.close_codes() == []
    await leave((peer, task))


@pytest.mark.asyncio
async def test_signing_out_closes_the_chat_of_that_device_alone(lounge, db_session, monkeypatch):
    _, room = lounge
    # Long enough for the sign-out to be written first: every session of the tests shares one
    # connection of SQLite, where a recheck would undo it halfway.
    monkeypatch.setattr(chat, "WS_PERM_RECHECK_INTERVAL_SEC", 0.5)
    phone, computer = chat_token("chatter_a"), chat_token("chatter_a")
    signed_out, other = ChatPeer(phone, room.id), ChatPeer(computer, room.id)
    task, others = await open_socket(signed_out, room.id), await open_socket(other, room.id)

    await close_sessions(db_session, phone)
    await db_session.commit()

    await asyncio.wait_for(task, timeout=2)
    assert signed_out.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]
    assert not others.done()
    copy = ChatPeer(phone, room.id)
    await asyncio.wait_for(await open_socket(copy, room.id), timeout=2)
    assert (copy.accepted, copy.close_codes()) == (False, [chat.WS_CLOSE_AUTH_FAILED])
    await leave((other, others))


@pytest.mark.asyncio
@pytest.mark.parametrize("held_back", ["address", "maintenance", "end of access"])
async def test_the_chat_closes_with_what_holds_its_member_back(lounge, db_session, monkeypatch, held_back):
    """Behind a proxy, whose address is not the visitor's: only theirs counts."""
    users, room = lounge
    monkeypatch.setattr(proxy, "TRUSTED_PROXIES", parse_trusted_proxies("127.0.0.1"))
    monkeypatch.setattr(chat, "WS_PERM_RECHECK_INTERVAL_SEC", 0.5)
    here, away = (ChatPeer(chat_token("chatter_a"), room.id) for _ in range(2))
    here.scope["headers"].append((b"x-forwarded-for", b"192.0.2.10"))
    away.scope["headers"].append((b"x-forwarded-for", b"192.0.2.20"))
    task, others = await open_socket(here, room.id), await open_socket(away, room.id)

    if held_back == "address":
        await create_block(db_session, admin_id=None, ip="192.0.2.10", username=None, scope="portal", permanent=True)
    elif held_back == "maintenance":
        await update_maintenance_settings(db_session, enabled=True)
    else:
        await update_profile(db_session, users["chatter_a"].id, access_end_date=datetime.now(timezone.utc))

    await asyncio.wait_for(task, timeout=2)
    assert here.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]
    if held_back == "address":
        assert not others.done()
        await leave((away, others))
    else:
        await asyncio.wait_for(others, timeout=2)
    again = ChatPeer(chat_token("chatter_a"), room.id)
    again.scope["headers"].append((b"x-forwarded-for", b"192.0.2.10"))
    await asyncio.wait_for(await open_socket(again, room.id), timeout=2)
    assert not again.accepted


@pytest.mark.asyncio
async def test_a_socket_opened_just_after_a_revocation_stays_open(lounge, db_session, monkeypatch):
    """The pivot and the new token fall within one second: only the fraction of
    iat tells them apart, at the handshake and at every recheck."""
    users, room = lounge
    monkeypatch.setattr(chat, "WS_PERM_RECHECK_INTERVAL_SEC", 0.05)
    await asyncio.sleep(1 - time.time() % 1 + 0.01)  # just past a whole second
    await update_profile(db_session, users["chatter_a"].id, tokens_invalidated_at=datetime.now(timezone.utc))
    peer = ChatPeer(chat_token("chatter_a"), room.id)
    task = await open_socket(peer, room.id)
    await asyncio.sleep(0.3)  # several rechecks
    assert peer.accepted and not task.done()
    await leave((peer, task))


class _Clock(datetime):
    ahead = timedelta()

    @classmethod
    def now(cls, tz=None):
        return datetime.now(tz) + cls.ahead


@pytest.mark.asyncio
async def test_recheck_error_is_logged_and_expiry_still_enforced(lounge, monkeypatch, caplog):
    """The hours of the token pass on a clock of the test: however slow the machine is."""
    _, room = lounge
    monkeypatch.setattr(chat, "WS_PERM_RECHECK_INTERVAL_SEC", 0.05)
    monkeypatch.setattr(chat, "datetime", _Clock)
    failed = []

    async def _db_down(*_args, **_kwargs):
        failed.append(True)
        raise RuntimeError("db down")

    peer = ChatPeer(chat_token("chatter_a"), room.id)
    with caplog.at_level(logging.WARNING, logger="mediakeeper.portal.chat"):
        task = await open_socket(peer, room.id)
        monkeypatch.setattr(chat, "_ws_still_authorized", _db_down)
        await wait_until(lambda: len(failed) > 2, timeout=10)
        assert not task.done(), "a failed recheck must not drop the socket"
        monkeypatch.setattr(_Clock, "ahead", timedelta(days=365))
        await asyncio.wait_for(task, timeout=10)
    assert peer.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]
    assert any("recheck failed" in record.message for record in caplog.records)


@pytest.mark.asyncio
async def test_watchdog_does_not_outlive_the_connection(lounge):
    _, room = lounge
    peer = ChatPeer(chat_token("chatter_a"), room.id)
    task = await open_socket(peer, room.id)
    await leave((peer, task))
    await asyncio.sleep(0)
    assert not [t for t in asyncio.all_tasks() if "_ws_watchdog" in repr(t.get_coro())]


@pytest.mark.asyncio
async def test_a_close_while_a_frame_is_processed_ends_the_handler_cleanly(lounge, monkeypatch):
    _, room = lounge
    monkeypatch.setattr(chat, "WS_PERM_RECHECK_INTERVAL_SEC", 0.1)
    release = asyncio.Event()
    real_send = chat.chat_svc.send_message

    async def _slow_send(*args, **kwargs):
        await release.wait()
        return await real_send(*args, **kwargs)

    async def _revoked(*_args, **_kwargs):
        return False

    monkeypatch.setattr(chat.chat_svc, "send_message", _slow_send)
    peer = ChatPeer(chat_token("chatter_a"), room.id)
    task = await open_socket(peer, room.id)
    await peer.say("m1")
    await asyncio.sleep(0.05)  # the handler now waits inside send_message
    monkeypatch.setattr(chat, "_ws_still_authorized", _revoked)
    await asyncio.sleep(0.3)  # the watchdog closes the socket meanwhile
    release.set()
    await asyncio.wait_for(task, timeout=2)  # re-raises if the handler crashed
    assert peer.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]
    assert chat._ws_per_user == {}


@pytest.mark.asyncio
async def test_a_frame_arriving_after_the_close_is_not_posted(lounge, db_session, monkeypatch):
    users, room = lounge
    monkeypatch.setattr(chat, "WS_PERM_RECHECK_INTERVAL_SEC", 0.1)
    peer = ChatPeer(chat_token("chatter_a"), room.id, late_close_reply=True)
    task = await open_socket(peer, room.id)
    await update_profile(db_session, users["chatter_a"].id, tokens_invalidated_at=datetime.now(timezone.utc))
    await wait_until(lambda: peer.close_codes())
    assert peer.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]

    await peer.say("late")  # sent before the client saw the close
    await asyncio.wait_for(task, timeout=2)
    assert (await db_session.execute(select(func.count()).select_from(ChatMessage))).scalar() == 0


@pytest.mark.asyncio
async def test_frames_the_chat_cannot_read_are_skipped(lounge):
    """A binary frame, JSON nested too deep, a number too long to parse, or content
    the database cannot store (a lone surrogate, a NUL): each is ignored and the
    socket keeps working."""
    _, room = lounge
    writer, listener = ChatPeer(chat_token("chatter_a"), room.id), ChatPeer(chat_token("chatter_b"), room.id)
    t_writer, t_listener = await open_socket(writer, room.id), await open_socket(listener, room.id)
    frames = (
        {"bytes": b"\x00\x01"},
        {"text": "[" * 100_000},
        {"text": '{"content": ' + "1" * 5000 + "}"},
        {"text": '{"content": "\\ud800"}'},
        {"text": '{"content": "a\\u0000b"}'},
    )
    for frame in frames:
        await writer.inbox.put({"type": "websocket.receive", **frame})
    await writer.say("still here")
    await wait_until(lambda: listener.contents() == ["still here"])
    await leave((writer, t_writer), (listener, t_listener))


@pytest.mark.asyncio
async def test_a_failed_accept_releases_the_socket_slot(lounge):
    _, room = lounge
    peer = ChatPeer(chat_token("chatter_a"), room.id, fail_accept=True)
    task = await open_socket(peer, room.id)
    with pytest.raises(OSError):
        await asyncio.wait_for(task, timeout=2)
    assert chat._ws_per_user == {}
    assert chat._ws_rooms == {}


@pytest.mark.asyncio
async def test_handshake_refuses_a_token_without_exp(lounge):
    _, room = lounge
    no_exp = jwt.encode(
        {"sub": "chatter_a", "scope": "portal", "iat": int(datetime.now(timezone.utc).timestamp())},
        SECRET_KEY,
        algorithm=ALGORITHM,
    )
    peer = ChatPeer(no_exp, room.id)
    task = await open_socket(peer, room.id)
    await asyncio.wait_for(task, timeout=2)
    assert not peer.accepted
    assert peer.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]


@pytest.mark.asyncio
async def test_handshake_refuses_an_account_with_a_temporary_password(lounge, db_session):
    """A temporary password opens nothing until it is changed, chat included."""
    users, room = lounge
    await db_session.execute(
        update(User)
        .where(User.id == users["chatter_a"].id)
        .values(must_change_password=True)
        .execution_options(synchronize_session="fetch")
    )
    await db_session.commit()
    peer = ChatPeer(chat_token("chatter_a"), room.id)
    task = await open_socket(peer, room.id)
    await asyncio.wait_for(task, timeout=2)
    assert not peer.accepted
    assert peer.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]


@pytest.mark.asyncio
async def test_handshake_refuses_an_oversized_token(lounge):
    """Validly signed but past the size cap: only the cap refuses it."""
    _, room = lounge
    oversized = session_token("chatter_a", "portal", pad="x" * MAX_TOKEN_LENGTH)
    peer = ChatPeer(oversized, room.id)
    task = await open_socket(peer, room.id)
    await asyncio.wait_for(task, timeout=2)
    assert not peer.accepted
    assert peer.close_codes() == [chat.WS_CLOSE_AUTH_FAILED]
