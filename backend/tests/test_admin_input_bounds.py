"""Bounds on admin/internal write surfaces: oversized, negative or
out-of-domain input is rejected at validation time (422) instead of
crashing the request or being stored unbounded. Endpoints sit behind the
backoffice auth, so this is defence-in-depth, not a public guard.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from api.duplicates import DeleteCopiesRequest
from api.duplicates import IgnoreRequest as DupIgnoreRequest
from api.duplicates_trash import EntriesRequest, TrashSettingsRequest
from api.media._release_tags import ReleaseTagsPayload
from api.portal.requests import BatchStatusQuery, CreateRequest, StatusUpdate
from api.portal.tickets import CreateTicket, TicketReplyBody, TicketStatusUpdate
from api.portal.xp_events import (
    MAX_BOOST_LIBRARIES,
    TitleCriteria,
    XpEventPayload,
    XpEventUpdate,
)
from api.scheduler import TaskUpdateRequest
from api.security import BlockRequest
from api.settings import (
    MediaFolderRequest,
    MediaFoldersSaveRequest,
    NetworkSettingsRequest,
    ToolSaveRequest,
)
from api.stats._exclusions import ExclusionRequest
from api.stats._users import MergeRequest
from api.watchlist import IgnoreRequest as WlIgnoreRequest
from api.watchlist import TrackRequest, UntrackRequest

# --- Pydantic schema bounds (no auth needed) ---

def test_track_request_rejects_unknown_media_type():
    with pytest.raises(ValidationError):
        TrackRequest(tmdb_id=1, media_type="series")


def test_track_request_accepts_movie_and_tv():
    assert TrackRequest(tmdb_id=1, media_type="movie").media_type == "movie"
    assert TrackRequest(tmdb_id=2, media_type="tv").media_type == "tv"


def test_track_request_rejects_oversized_name():
    with pytest.raises(ValidationError):
        TrackRequest(tmdb_id=1, media_type="movie", name="x" * 501)


def test_track_request_rejects_negative_counts():
    with pytest.raises(ValidationError):
        TrackRequest(tmdb_id=1, media_type="movie", total_seasons=-1)


def test_untrack_request_rejects_unknown_media_type():
    with pytest.raises(ValidationError):
        UntrackRequest(tmdb_id=1, media_type="bogus")


def test_watchlist_ignore_request_caps_item_and_list():
    with pytest.raises(ValidationError):
        WlIgnoreRequest(keys=["x" * 513])
    with pytest.raises(ValidationError):
        WlIgnoreRequest(keys=["k"] * 1001)


def test_dup_ignore_request_caps_item_and_list():
    with pytest.raises(ValidationError):
        DupIgnoreRequest(keys=["x" * 513])
    with pytest.raises(ValidationError):
        DupIgnoreRequest(keys=["k"] * 1001)


_SHOWN = {"path": "/media/a.mkv", "audio": ["eng"]}
_LEAVING = {**_SHOWN, "title": "Test Movie", "kept": [_SHOWN]}
_SETTINGS = {"on": True, "days": 30}


def test_copies_to_delete_reject_negative_sizes_and_oversized_fields():
    assert DeleteCopiesRequest(for_good=True, copies=[_LEAVING])
    for wrong in ({"size_bytes": -1}, {"title": "t" * 4097}, {"path": "p" * 4097}, {"kept": [_SHOWN] * 1001}):
        with pytest.raises(ValidationError):
            DeleteCopiesRequest(for_good=True, copies=[{**_LEAVING, **wrong}])


def test_a_request_about_the_trash_caps_its_entries():
    assert EntriesRequest(ids=["0" * 32] * 100)
    with pytest.raises(ValidationError):
        EntriesRequest(ids=["0" * 32] * 101)


def test_dup_schemas_reject_unknown_fields():
    with pytest.raises(ValidationError):
        DupIgnoreRequest(keys=["k"], bogus=1)
    with pytest.raises(ValidationError):
        DeleteCopiesRequest(for_good=True, copies=[_LEAVING], bogus=1)
    with pytest.raises(ValidationError):
        EntriesRequest(ids=["0" * 32], bogus=1)
    with pytest.raises(ValidationError):
        TrashSettingsRequest(**_SETTINGS, replaces=_SETTINGS, bogus=1)


def test_stats_schemas_reject_unknown_fields():
    with pytest.raises(ValidationError):
        MergeRequest(target_user_id="u1", bogus=1)
    with pytest.raises(ValidationError):
        ExclusionRequest(mode="exact", value="x", bogus=1)


def test_exclusion_request_validates_mode_and_value():
    """Bad mode / blank value are rejected at the schema (422 at the route)
    instead of the old 200 + {"error": ...} contract."""
    with pytest.raises(ValidationError):
        ExclusionRequest(mode="bogus", value="x")
    with pytest.raises(ValidationError):
        ExclusionRequest(mode="exact", value="   ")
    # A valid payload strips the value.
    assert ExclusionRequest(mode="contains", value="  hi  ").value == "hi"


def test_release_tags_schema_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        ReleaseTagsPayload(tags=["1080p"], bogus=1)


def test_request_schemas_reject_unknown_fields():
    with pytest.raises(ValidationError):
        CreateRequest(tmdb_id=1, media_type="movie", title="X", bogus=1)
    with pytest.raises(ValidationError):
        StatusUpdate(status="approved", bogus=1)
    with pytest.raises(ValidationError):
        BatchStatusQuery(tmdb_ids=[1], bogus=1)


def test_ticket_schemas_reject_unknown_fields():
    with pytest.raises(ValidationError):
        CreateTicket(
            media_title="X", media_type="other", issue_type="audio",
            description="d", bogus=1,
        )
    with pytest.raises(ValidationError):
        TicketReplyBody(content="hi", bogus=1)
    with pytest.raises(ValidationError):
        TicketStatusUpdate(status="open", bogus=1)


def test_xp_event_schemas_reject_unknown_fields():
    now = datetime.now(timezone.utc)
    with pytest.raises(ValidationError):
        XpEventPayload(name="X", starts_at=now, ends_at=now, bogus=1)
    with pytest.raises(ValidationError):
        XpEventUpdate(name="X", bogus=1)
    with pytest.raises(ValidationError):
        TitleCriteria(bogus=1)


def test_xp_event_title_criteria_caps_the_libraries():
    """A bonus holds a bounded list of library ids, each of a bounded length."""
    assert TitleCriteria().libraries == []
    assert TitleCriteria(libraries=["lib-1"] * MAX_BOOST_LIBRARIES).libraries
    with pytest.raises(ValidationError):
        TitleCriteria(libraries=["lib-1"] * (MAX_BOOST_LIBRARIES + 1))
    with pytest.raises(ValidationError):
        TitleCriteria(libraries=["x" * 101])
    with pytest.raises(ValidationError):
        TitleCriteria(libraries=[""])


def test_settings_schemas_reject_unknown_fields():
    with pytest.raises(ValidationError):
        ToolSaveRequest(enabled=True, bogus=1)
    with pytest.raises(ValidationError):
        MediaFolderRequest(label="Movies", path="/data/movies", bogus=1)
    with pytest.raises(ValidationError):
        MediaFoldersSaveRequest(folders=[], bogus=1)
    with pytest.raises(ValidationError):
        NetworkSettingsRequest(image_cache_enabled=True, bogus=1)


def test_security_scheduler_schemas_reject_unknown_fields():
    with pytest.raises(ValidationError):
        BlockRequest(username="x", bogus=1)
    with pytest.raises(ValidationError):
        TaskUpdateRequest(enabled=True, bogus=1)


# --- Route param bounds (Query / Path) via the authenticated client ---

@pytest.mark.asyncio
async def test_history_rejects_negative_limit(authed_client):
    r = await authed_client.get("/api/notifications/history?limit=-1")
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_history_rejects_oversized_limit(authed_client):
    r = await authed_client.get("/api/notifications/history?limit=10000")
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_history_accepts_in_range_limit(authed_client):
    r = await authed_client.get("/api/notifications/history?limit=50")
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_alert_seen_rejects_oversized_id(authed_client):
    r = await authed_client.post("/api/alerts/seen/" + "x" * 200)
    assert r.status_code == 422
