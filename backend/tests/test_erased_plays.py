"""Plays that go leave their date in the journal of whoever they were of."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, func, select, update

from models.playback_stats import PlaybackSession
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from services.portal.admin_users_constants import ACTION_USER_PLAYS_ERASED
from services.portal.admin_users_emby import import_selected_emby_users
from services.portal.admin_users_links import link_emby_accounts, sync_emby_links
from services.portal.erased_plays import (
    load_erasures,
    load_measured_since,
    note_erased_plays,
)
from services.stats import (
    delete_user_stats,
    merge_user_stats,
    purge_jellystats_import,
)
from tests._portal_profile_helpers import make_portal_user

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)


async def _play(db, name: str, n: int, *, key: str = "play", item_type: str = "Movie", emby_id: str | None = None) -> int:
    row = PlaybackSession(
        session_key=f"{key}_{name}-{n}", user_id=emby_id or f"emby-{name}", user_name=name, item_id=f"film-{n}", item_name="Test Movie",
        item_type=item_type, started_at=NOW - timedelta(days=n), is_active=False,
    )
    db.add(row)
    await db.flush()
    return row.id


async def _noted(db) -> dict[int, tuple[int | None, dict]]:
    rows = (await db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == ACTION_USER_PLAYS_ERASED))).all()
    assert len({row.target_user_id for row in rows}) == len(rows)
    return {row.target_user_id: (row.admin_user_id, row.payload) for row in rows}


@pytest.fixture
async def members(db_session) -> dict[str, int]:
    return {name: (await make_portal_user(db_session, username=name))[0].id for name in ("alice", "bob", "carol")}


async def test_an_import_taken_back_is_noted_for_each_player_it_told_of(db_session, members):
    for n, (name, key) in enumerate((("alice", "js"), ("alice", "jsplugin"), ("alice", "play"), ("bob", "js"), ("carol", "play"), ("frank", "js"))):
        await _play(db_session, name, n, key=key)
    await db_session.commit()

    await purge_jellystats_import(db_session, admin_user_id=99)

    assert await _noted(db_session) == {members["alice"]: (99, {"plays": 2}), members["bob"]: (99, {"plays": 1}), None: (99, {"plays": 1})}
    await purge_jellystats_import(db_session)  # nothing left: nothing to say
    assert len(await _noted(db_session)) == 3


async def test_plays_erased_from_the_activity_are_noted_music_aside(authed_client, db_session, admin_user, members):
    first, second = [await _play(db_session, "alice", n) for n in range(2)]
    song = await _play(db_session, "bob", 1, item_type="Audio")
    await db_session.commit()

    assert (await authed_client.delete(f"/api/stats/activity/{first}")).status_code == 200
    assert await _noted(db_session) == {members["alice"]: (admin_user.id, {"plays": 1})}
    assert (await authed_client.post("/api/stats/activity/bulk-delete", json={"ids": [second, song, 999]})).status_code == 200

    rows = (await db_session.scalars(select(AdminAuditLog).where(AdminAuditLog.action == ACTION_USER_PLAYS_ERASED))).all()
    assert [(row.target_user_id, row.payload) for row in rows] == [(members["alice"], {"plays": 1})] * 2


async def test_statistics_erased_or_given_to_another_are_noted_for_whoever_loses_them(db_session, members):
    await _play(db_session, "alice", 1)
    await _play(db_session, "bob", 1)
    await _play(db_session, "carol", 1)
    # Before the media server was installed again: hers all the same, by its name.
    await _play(db_session, "carol", 2, emby_id="emby-former")
    await db_session.commit()

    await delete_user_stats(db_session, "emby-alice", admin_user_id=99)
    await merge_user_stats(db_session, "emby-former", "emby-carol", admin_user_id=99)
    assert await _noted(db_session) == {members["alice"]: (99, {"plays": 1})}

    await merge_user_stats(db_session, "emby-carol", "emby-bob", admin_user_id=99)
    assert (await _noted(db_session))[members["carol"]] == (99, {"plays": 2})
    assert members["bob"] not in await _noted(db_session)


async def _known_on_emby(db, monkeypatch, **names: str) -> None:
    """The media server lists these users: their id after « emby- » -> their name."""
    known = [{"Id": f"emby-{emby_id}", "Name": name} for emby_id, name in names.items()]
    for module in ("admin_users_links", "admin_users_emby"):
        monkeypatch.setattr(f"services.portal.{module}.list_emby_users", AsyncMock(return_value=known))
    await db.commit()


async def _link(db, account: int, emby_id: str) -> dict:
    profile_id = await db.scalar(select(UserProfile.id).where(UserProfile.user_id == account))
    return await link_emby_accounts(db, [(profile_id, emby_id)], admin_user_id=99)


@pytest.mark.parametrize(("name", "noted"), [("Alice D.", {"plays": 2, "left_with": ["emby-alice"]}), ("ALICE", None)], ids=["another name", "her own, that still claims them"])
async def test_a_member_linked_to_another_account_leaves_their_plays_there(db_session, members, monkeypatch, name, noted):
    for n, kind in enumerate(("Movie", "Episode", "Audio")):
        await _play(db_session, name, n, item_type=kind, emby_id="emby-alice")
    await _play(db_session, "bob", 9)
    await _known_on_emby(db_session, monkeypatch, alice=name, new="Alice again")

    assert (await _link(db_session, members["alice"], "emby-new"))["linked"] == 1

    assert await _noted(db_session) == ({members["alice"]: (99, noted)} if noted else {})


async def test_a_member_who_gets_an_account_of_their_own_leaves_nothing_to_whoever_stays(db_session, members, monkeypatch):
    """Carol and Bob shared one: her plays bear her name, that claims none of a linked account."""
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == members["carol"]).values(emby_user_id="emby-bob"))
    for n, name in enumerate(("bob", "carol", "carol")):
        await _play(db_session, name, n, emby_id="emby-bob")
    await _known_on_emby(db_session, monkeypatch, bob="bob", carol="carol")

    await _link(db_session, members["carol"], "emby-carol")

    assert await _noted(db_session) == {members["carol"]: (99, {"plays": 2, "left_with": ["emby-bob"]})}


@pytest.mark.parametrize("meanwhile", ["nothing", "erased, nobody had them", "erased, Bob had them", "linked to a third one"])
async def test_a_link_given_back_brings_the_plays_with_it(db_session, members, monkeypatch, meanwhile):
    """A wrong click on the page of a member: nothing was lost, unless some of them went before she had them back."""
    alice, bob = members["alice"], members["bob"]
    for n in range(2):
        await _play(db_session, "Alice D.", n, emby_id="emby-alice")
    await _known_on_emby(db_session, monkeypatch, alice="Alice D.", bob="bob", new="Alice again", other="Somebody")
    await _link(db_session, alice, "emby-new")
    assert alice in await load_erasures(db_session)
    if meanwhile.startswith("erased"):
        if "Bob" in meanwhile:
            await _link(db_session, bob, "emby-alice")
        await delete_user_stats(db_session, "emby-alice")
        await _link(db_session, bob, "emby-bob")
    elif meanwhile.startswith("linked"):
        await _link(db_session, alice, "emby-other")
        assert alice in await load_erasures(db_session)
    await _link(db_session, alice, "emby-alice")
    assert (alice in await load_erasures(db_session)) is meanwhile.startswith("erased")


async def test_a_link_refused_or_already_there_notes_nothing(db_session, members, monkeypatch):
    await _play(db_session, "Alice D.", 1, emby_id="emby-alice")
    await _known_on_emby(db_session, monkeypatch, alice="Alice D.", bob="bob")
    assert (await _link(db_session, members["alice"], "emby-bob"))["refused"]
    assert (await _link(db_session, members["alice"], "emby-alice"))["linked"] == 1
    assert await _noted(db_session) == {}


@pytest.mark.parametrize("how", ["matched by name", "imported"])
async def test_an_account_that_takes_over_a_former_one_takes_its_plays(db_session, members, monkeypatch, how):
    """Its rows bear the name of Bob, who has no link and claimed them, until somebody else holds that account."""
    await db_session.execute(update(UserProfile).where(UserProfile.user_id.in_([members["bob"], members["alice"]])).values(emby_user_id=None))
    await _play(db_session, "bob", 1, emby_id="emby-renamed")
    await _known_on_emby(db_session, monkeypatch, renamed="alice" if how == "matched by name" else "Dana")

    if how == "matched by name":
        assert (await sync_emby_links(db_session, admin_user_id=99))["updated"] == 1
    else:
        assert (await import_selected_emby_users(db_session, emby_user_ids=["emby-renamed"], admin_user_id=99))["created"] == 1

    assert await _noted(db_session) == {members["bob"]: (99, {"plays": 1, "left_with": ["emby-renamed"]})}


async def test_the_first_play_that_was_measured_is_remembered_once_erased(db_session, members):
    """What was won before it was won on estimates: without it, the ones after would pass for such."""
    assert await load_measured_since(db_session) is None
    await _play(db_session, "alice", 9, emby_id="emby-former")  # hers by its name, and an estimate
    for n in (5, 4, 3):
        await db_session.execute(update(PlaybackSession).where(PlaybackSession.id == await _play(db_session, "alice", n)).values(measured=True))
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.id == await _play(db_session, "bob", 2)).values(measured=True))
    await db_session.commit()
    assert await load_measured_since(db_session) == NOW - timedelta(days=5)

    hers = PlaybackSession.user_name == "alice"
    await note_erased_plays(db_session, hers, admin_user_id=None)
    await db_session.execute(delete(PlaybackSession).where(hers))
    await db_session.commit()

    assert await _noted(db_session) == {members["alice"]: (None, {"plays": 4, "measured_since": (NOW - timedelta(days=5)).isoformat()})}
    assert await load_measured_since(db_session) == NOW - timedelta(days=5)
    await delete_user_stats(db_session, "emby-bob")  # the last one, and a later day
    assert await load_measured_since(db_session) == NOW - timedelta(days=5)


async def test_nothing_is_noted_when_nothing_was_erased(db_session, members, monkeypatch):
    """The trace and the plays go together, or not at all."""
    await _play(db_session, "alice", 1, key="js")
    await db_session.commit()

    left = []

    async def broken() -> None:
        left.append(await db_session.scalar(select(func.count()).select_from(PlaybackSession)))
        raise ConnectionError

    monkeypatch.setattr(db_session, "commit", broken)
    with pytest.raises(ConnectionError):
        await purge_jellystats_import(db_session)
    monkeypatch.undo()
    await db_session.rollback()
    assert left == [0]  # both were ready by the only commit there is
    assert await _noted(db_session) == {}
    assert (await db_session.scalars(select(PlaybackSession.id))).all()
