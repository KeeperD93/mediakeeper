"""Many players loaded together answer as each of them alone, and what they share is read once."""
import random
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import fields, replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, insert, select, update

from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal.achievements_utils import _player_identity
from services.portal.gdpr_erased import _key
from services.portal.playback_owner import load_bearers, played_by
from services.portal.trophy_rules import (
    RULES,
    Need,
    Others,
    Player,
    Shared,
    load_player,
)
from services.portal.trophy_rules._player import ALWAYS
from services.settings import set_setting
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_history_helpers import EXCLUDED, make_history

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)
DAY = timedelta(days=1)
# At most, for one more player: theirs alone, wherever it is kept.
EACH_ONE = 25
# What asks about the whole instance: every play, every gain, every library.
OF_ALL = (
    "playback_sessions.item_type NOT IN", "FROM xp_ledger JOIN users", "xp_ledger.created_at <", "FROM library_cache WHERE",
    "library_titles.arrived_at <=",
)


def _in_order(player: Player) -> Player:
    """The plays of the others come in no order at all."""
    return replace(player, others=Others(sorted(player.others.plays, key=repr)))


async def _pay(db, rng: random.Random) -> None:
    """Every title watched to the end, as the ledger has it: most to whoever watched it, some to somebody
    else, some for a play that is gone."""
    plays = (await db.scalars(select(PlaybackSession).where(PlaybackSession.completed_at.is_not(None)))).all()
    db.add_all(done := [PlaybackCompletion(
        session_id=play.id, user_id=play.user_id, user_name=play.user_name, item_id=play.item_id, item_type=play.item_type,
        item_name=play.item_name, runtime_seconds=5400, watched_seconds=5400, completed_at=play.completed_at,
    ) for play in plays])
    await db.flush()
    owners = {bearer: account for account, bearers in (await load_bearers(db)).items() for bearer in bearers}
    rows = {}
    for title in done:
        owner = owners.get((title.user_id, title.user_name))
        if owner is None or rng.random() < 0.1:
            continue
        gone = rng.random() < 0.01
        rows[owner, f"{title.item_id}:c{title.id + 100_000 * gone}"] = title.completed_at
    if rows:
        await db.execute(insert(XpLedger), [
            {"user_id": owner, "action": "watch_movie", "reference": reference, "xp": 10, "created_at": at}
            for (owner, reference), at in rows.items()
        ])
    await db.commit()


@contextmanager
def _statements(db) -> Iterator[list[str]]:
    seen: list[str] = []

    def note(_conn, _cursor, statement, *_) -> None:
        seen.append(" ".join(statement.split()))

    event.listen(db.bind.sync_engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(db.bind.sync_engine, "before_cursor_execute", note)


async def _a_world(db, seed: int) -> list[int]:
    """The four members of a drawn history, one more nobody links to the media server, and what their
    lives left: an account switched off, a name erased, plays and gains that no longer agree."""
    rng = random.Random(seed)
    players = await make_history(db, seed, plays=120)
    erin, _ = await make_portal_user(db, username="erin", emby_user_id=None)
    if seed % 2:
        await set_setting(db, "stats.exclusions", EXCLUDED)
    if seed % 3 == 0:
        await db.execute(update(User).where(User.id == players["carol"]).values(is_active=False))
    if seed % 3 == 1:  # Nobody shares an account of the media server any more.
        await db.execute(update(UserProfile).where(UserProfile.user_id == players["carol"]).values(emby_user_id="emby-carol"))
    if seed % 5 == 0:
        await set_setting(db, _key("name", "bob"), "1")
    await db.commit()
    if seed % 4:
        await _pay(db, rng)
    if seed % 4 == 2:  # Bob's plays went to Alice.
        await db.execute(update(PlaybackSession).where(PlaybackSession.user_id == "emby-bob").values(
            user_id="emby-alice", user_name="alice",
        ))
        await db.commit()
    return [*players.values(), erin.id]


@pytest.mark.parametrize("seed", range(1, 9))
async def test_a_player_is_the_same_alone_or_among_all_the_others(db_session, seed):
    players = await _a_world(db_session, seed)
    together = Shared(db_session)
    watched = 0
    for user_id in players:
        alone = await load_player(db_session, user_id, RULES, now=NOW, dated=True)
        among = await load_player(db_session, user_id, RULES, now=NOW, dated=True, shared=together)
        watched += len(alone.plays)
        alone, among = _in_order(alone), _in_order(among)
        for field in fields(Player):
            assert getattr(among, field.name) == getattr(alone, field.name), (user_id, field.name)
        for key, rule in RULES.items():
            if not rule.at_its_turn:
                assert rule.read(among) == rule.read(alone), (user_id, key)
    assert watched > 100


@pytest.mark.parametrize(("seed", "certain"), [(2, False), (7, True)])
async def test_the_drawn_worlds_leave_doubts_of_each_kind(db_session, seed, certain):
    """Or the comparison above would say nothing of them: from always, or from some day on."""
    found = set()
    for user_id in await _a_world(db_session, seed):
        player = await load_player(db_session, user_id, RULES, now=NOW, dated=True, shared=Shared(db_session))
        found |= {need for need, moment in player.doubts.items() if (moment != ALWAYS) is certain}
    assert {Need.PLAYS, Need.OTHERS} <= found


async def test_the_plays_of_each_account_are_those_it_owns(db_session):
    """One question for all, or one each: the same rule draws the line."""
    await _a_world(db_session, 3)
    accounts = (await db_session.execute(select(User.id, User.username, User.is_active))).all()
    bearers = await load_bearers(db_session)
    assert len(accounts) == 5
    for account, _, _ in accounts:
        theirs = await db_session.execute(select(PlaybackSession.user_id, PlaybackSession.user_name).where(
            played_by(PlaybackSession, *await _player_identity(db_session, account)),
        ).distinct())
        assert bearers.get(account, set()) == {tuple(row) for row in theirs}


async def test_what_fifty_players_share_is_read_once(db_session):
    first = (await _a_world(db_session, 1))[0]
    members = [(await make_portal_user(db_session, username=f"member-{n}"))[0].id for n in range(49)]

    with _statements(db_session) as one:
        await load_player(db_session, first, RULES, now=NOW, dated=True, shared=Shared(db_session))
    with _statements(db_session) as fifty:
        together = Shared(db_session)
        for user_id in (first, *members):
            await load_player(db_session, user_id, RULES, now=NOW, dated=True, shared=together)

    assert len(fifty) - len(one) <= 49 * EACH_ONE
    for question in OF_ALL:
        assert sum(question in statement for statement in fifty) == 1, question
