"""The polls in the export of a member's data: what they answered, when the server knows it."""
import io
import json
import zipfile

import pytest
from sqlalchemy import select

from models.portal.profile import UserProfile
from services.portal.gdpr import build_export_zip
from tests._polls_helpers import NAMED, POLLS, add_poll, answered, ended, signed_in
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio


async def test_a_member_takes_away_their_answers_and_nobody_elses(client, db_session):
    alice, _ = await make_portal_user(db_session, username="alice")
    for name, role in (("bob", "viewer"), ("ada", "admin")):
        await make_portal_user(db_session, username=name, role=role)
    named = await add_poll(db_session, free_text=True, multiple=True, **NAMED)
    written = await add_poll(db_session, question="Your favourite?", options=[], free_text=True, **NAMED)
    anonymous = await add_poll(db_session, question="Between us?", free_text=True)
    await answered(client, "alice", named, [2, 1], text="A western", key=None)
    await answered(client, "alice", written, [0], text="Rude", key=None)
    await answered(client, "alice", anonymous, [2], text="My secret")
    await answered(client, "bob", named, [0], key=None)
    await signed_in(client, "ada").post(f"{POLLS}/{written}/answers/remove", json={"text": "Rude"})

    async def exported() -> tuple[list[dict], str]:
        profile = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == alice.id))
        archive = zipfile.ZipFile(io.BytesIO((await build_export_zip(db_session, alice, profile))[0]))
        return json.loads(archive.read("poll_answers.json")), archive.read("README.txt").decode()

    polls, readme = await exported()
    assert polls == [
        {"poll_id": named, "question": "Which movie?", "anonymous": False, "answers": ["Drama"], "text": "A western"},
        {"poll_id": written, "question": "Your favourite?", "anonymous": False, "answers": None, "text": None},
        {"poll_id": anonymous, "question": "Between us?", "anonymous": True, "answers": None, "text": None},
    ]
    assert "nothing here tells which one is yours" in readme

    await ended(db_session, named, written, anonymous)
    assert [poll["poll_id"] for poll in (await exported())[0]] == [named, written]
