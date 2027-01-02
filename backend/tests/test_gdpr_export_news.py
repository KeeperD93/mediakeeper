"""The news in the export of a member's data: what they saw, opened and reacted to, and nobody else."""
import io
import json
import zipfile

from sqlalchemy import select

from models.portal.news import NewsActivity
from models.portal.profile import UserProfile
from services.portal.gdpr import build_export_zip
from tests._news_helpers import add_news, reacted
from tests._news_helpers import opened as open_news
from tests._news_helpers import seen as see
from tests._portal_profile_helpers import make_portal_user


async def test_a_member_takes_away_what_they_did_with_the_news(client, db_session):
    alice, _ = await make_portal_user(db_session, username="alice")
    await make_portal_user(db_session, username="bob")
    opened, seen = await add_news(db_session, "Opened"), await add_news(db_session, "Seen")
    await open_news(client, "alice", opened)
    await reacted(client, "alice", opened, "wow")
    assert await see(client, "alice", seen) == 200
    await reacted(client, "bob", seen, "sad")

    profile = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == alice.id))
    archive = zipfile.ZipFile(io.BytesIO((await build_export_zip(db_session, alice, profile))[0]))
    first, second = json.loads(archive.read("news_activity.json"))

    row = await db_session.scalar(select(NewsActivity).where(NewsActivity.news_id == opened))
    assert first == {
        "news_id": opened, "title": "Opened", "times_opened": 1, "reaction": "wow",
        "seen_at": row.seen_at.isoformat(), "first_opened_at": row.first_opened_at.isoformat(),
        "last_opened_at": row.last_opened_at.isoformat(), "reacted_at": row.reacted_at.isoformat(),
    }
    assert (second["title"], second["times_opened"], second["first_opened_at"], second["reaction"]) == ("Seen", 0, None, None)
    assert "administrators see them with your name" in archive.read("README.txt").decode()
