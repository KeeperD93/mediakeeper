"""Typed sub-models for the subtitle batch payloads.

``operations`` / ``items`` were ``list[dict]`` (free-form, no inner
validation). They are now ``list[<typed sub-model>]`` so a malformed inner
object (unknown key, wrong type) is rejected up front. The routes still hand
plain dicts to the services, through ``model_dump()`` at the boundary.
"""
from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from api.subtitles._schemas import (
    AvailableCountRequest,
    BatchDownloadRequest,
    BatchRemoveStreamsRequest,
)

TRACK = {"index": 1, "type": "audio", "language": "eng", "title": ""}
OPERATION = {"item_id": "i", "file_size": 9, "streams": [TRACK]}


def test_batch_remove_operation_validates_inner_object():
    BatchRemoveStreamsRequest(operations=[OPERATION])
    for operation in (
        OPERATION | {"evil": True},  # unknown inner key
        OPERATION | {"streams": [TRACK | {"evil": True}]},
        OPERATION | {"streams": [TRACK | {"index": "abc"}]},  # wrong inner type
        {"item_id": "i"},  # missing required inner field
    ):
        with pytest.raises(ValidationError):
            BatchRemoveStreamsRequest(operations=[operation])


def test_batch_download_item_validates_inner_object():
    BatchDownloadRequest(items=[{"imdb_id": "tt1"}])  # optional fields default
    BatchDownloadRequest(items=[])
    with pytest.raises(ValidationError):  # unknown inner key
        BatchDownloadRequest(items=[{"imdb_id": "tt1", "evil": True}])
    with pytest.raises(ValidationError):  # wrong inner type (season is int)
        BatchDownloadRequest(items=[{"season": "not-an-int"}])


def test_available_count_item_validates_inner_object():
    AvailableCountRequest(items=[{"imdb_id": "tt1", "tmdb_id": "42", "type": "Movie"}])
    AvailableCountRequest(items=[{}])  # all fields optional
    with pytest.raises(ValidationError):  # unknown inner key
        AvailableCountRequest(items=[{"imdb_id": "tt1", "evil": True}])


@pytest.mark.asyncio
@pytest.mark.parametrize("asked", [{}, {"accept_region_loss": True}])
async def test_batch_remove_streams_answers_in_the_order_received(authed_client, asked):
    """One call per operation, whichever ends first, each with its own outcome."""
    async def fake_remove(db, item_id, streams, file_size, *, accept_region_loss):
        assert (streams, file_size) == ([TRACK], 9)
        # Never lost without being asked for.
        assert accept_region_loss is bool(asked)
        if item_id == "slow":
            await asyncio.sleep(0.02)
            return {"error": "stream_changed"}
        return {"success": True}

    with patch("api.subtitles._discovery.remove_streams", new=fake_remove):
        r = await authed_client.post(
            "/api/subtitles/batch-remove-streams",
            json={"operations": [OPERATION | {"item_id": "slow"}, OPERATION | {"item_id": "fast"}], **asked},
        )
    assert r.status_code == 200
    assert r.json() == {"results": [
        {"item_id": "slow", "error": "stream_changed"},
        {"item_id": "fast", "success": True},
    ]}


@pytest.mark.asyncio
async def test_available_count_route_dumps_typed_items_to_service(authed_client):
    """The route model_dump()s the typed items, so the unchanged service
    still receives plain dicts (not Pydantic models)."""
    captured = {}

    async def fake_counts(db, items):
        captured["items"] = items
        return {"counts": {}}

    with patch("api.subtitles._discovery.get_available_counts", new=fake_counts):
        r = await authed_client.post(
            "/api/subtitles/available-count",
            json={"items": [{"imdb_id": "tt1", "tmdb_id": "42", "type": "Movie"}]},
        )
    assert r.status_code == 200
    assert captured["items"] == [{"imdb_id": "tt1", "tmdb_id": "42", "type": "Movie"}]
