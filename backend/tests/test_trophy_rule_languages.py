"""The plays of an older version bear the languages of the first tracks of their file: which ones count."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.trophy_rules import RULES, load_player
from services.portal.trophy_rules._play import Title
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_rule_helpers import a_play, value_of

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
DAY = timedelta(days=1)


def _finished(n: int, language: str, **fields) -> PlaybackSession:
    at = NOON + DAY * n
    return PlaybackSession(
        session_key=f"play-{n}", user_id="emby-alice", user_name="alice", item_id=f"item-{n}", item_name="Test Movie",
        item_type="Movie", started_at=at, ended_at=at, completed_at=at, is_active=False, audio_language=language, **fields,
    )


@pytest.mark.parametrize(("key", "file_name", "certain", "value"), [
    ("audio_languages", None, None, 0),
    ("audio_languages", None, False, 0),
    ("audio_languages", None, True, 1),
    ("audio_languages", "Test Movie.mkv", None, 1),
    ("secret_purist", None, None, 0),
    ("secret_purist", None, False, 0),
    ("secret_purist", None, True, 1),
    ("secret_purist", "Test Movie.mkv", None, 1),
    # The file held one language to hear: which subtitles were on screen, nothing tells.
    ("subtitle_languages", None, True, 0),
    ("subtitle_languages", "Test Movie.mkv", None, 1),
])
def test_a_language_counts_when_it_was_heard_or_read_for_certain(key, file_name, certain, value):
    film = a_play(NOON, audio_language="fre", subtitle_language="fre", file_name=file_name, language_certain=certain)
    french = Title(2001, "fr", None, None, removed=False, name="Test Movie")
    assert value_of(key, [film], titles={"item-1": french}) == value


def test_a_certain_play_from_before_makes_nobody_bilingual():
    plays = [
        a_play(NOON, audio_language="fre", file_name=None, language_certain=True), a_play(NOON + DAY, audio_language="eng"),
    ]
    assert value_of("secret_bilingual", plays) == 0
    assert value_of("audio_languages", plays) == 2


@pytest.mark.asyncio
async def test_what_was_earned_stays_and_only_certain_plays_add_to_it(db_session):
    """Three languages noted by an older version, heard or not, had given the first tier."""
    alice, _ = await make_portal_user(db_session, username="alice")
    await seed_achievements(db_session)
    before = [_finished(n, code) for n, code in enumerate(("fre", "eng", "jpn", "ger", "spa"))]
    db_session.add_all([*before, UserAchievement(
        user_id=alice.id, achievement_id="globe_trotter_1", progress=3, unlocked=True, unlocked_at=NOON,
    )])
    await db_session.commit()

    async def second_tier() -> tuple[int, bool]:
        await db_session.commit()
        await check_all_achievements(db_session, alice.id)
        held = dict((await db_session.execute(
            select(UserAchievement.achievement_id, UserAchievement.unlocked).where(UserAchievement.user_id == alice.id)
        )).all())
        assert held["globe_trotter_1"] is True
        player = await load_player(db_session, alice.id, ["audio_languages"])
        return RULES["audio_languages"].read(player).value, held.get("globe_trotter_2", False)

    assert await second_tier() == (0, False)
    for play in before[:4]:
        play.language_certain = True
    before[4].language_certain = False
    assert await second_tier() == (4, False)
    db_session.add(_finished(9, "kor", file_name="Test Movie.mkv"))
    assert await second_tier() == (5, True)
