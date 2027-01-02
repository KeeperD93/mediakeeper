"""The versions kept that stand for a file of the trash: it is their presence, and nothing else, that lets it go."""
from __future__ import annotations

from pathlib import Path

import pytest
from _duplicates_bench import copy, media_root
from _trash_bench import daily_task, put, waiting

from services.duplicate_trash import _task
from services.settings import set_setting


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path).resolve()


@pytest.fixture
async def days_pass(monkeypatch, db_session, media):
    """The daily task, with a delay of two days: what is put there goes at the third passage."""
    await set_setting(db_session, "duplicates.trash_days", "2")
    return daily_task(monkeypatch, db_session)


async def test_a_version_kept_that_goes_during_the_passage_no_longer_stands(media, monkeypatch, days_pass):
    """Large files leave one by one: what was seen before the first is no longer true at the last."""
    kept = {name: copy(media, f"Kept/{name}") for name in "ABC"}
    for name, version in kept.items():
        put(copy(media, name), version)
    await days_pass(2)
    erase = _task.erase

    def alice_deletes_the_others(trash, entry_id, **how):
        [leaving] = [entry["folder"] for entry in waiting(media) if entry["id"] == entry_id]
        for name, version in kept.items():
            if name != leaving:
                version.unlink(missing_ok=True)
        return erase(trash, entry_id, **how)

    monkeypatch.setattr(_task, "erase", alice_deletes_the_others)
    await days_pass(1)

    left = [entry["folder"] for entry in waiting(media)]
    assert sorted(left + [name for name, version in kept.items() if version.exists()]) == ["A", "B", "C"]
