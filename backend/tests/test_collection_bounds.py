"""Bounds on collection inputs: oversized lists are rejected at
validation time instead of being processed unbounded, and the availability
fan-out is capped so a large batch can't saturate Emby + TMDB.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

import api.portal.availability as availability
from api.media._move import BatchDeleteRequest
from api.portal import _member_picks
from api.portal._events_rooms import CreateMKEvent, MKEventMedia
from api.portal.availability import AvailabilityQuery
from api.portal.lists import ItemsMove, ItemsRemove
from api.portal.onboarding import OnboardingChoices
from api.portal.profiles import ProfileUpdate
from api.portal.requests import CreateRequest
from api.portal.tickets import CreateTicket

# --- Pydantic list-length bounds (no auth needed) ---

def test_availability_query_caps_items():
    with pytest.raises(ValidationError):
        AvailabilityQuery(items=[{"tmdb_id": i} for i in range(501)])


def test_batch_delete_caps_paths():
    with pytest.raises(ValidationError):
        BatchDeleteRequest(paths=["x"] * 1001)


def test_items_remove_caps_lists():
    with pytest.raises(ValidationError):
        ItemsRemove(item_ids=list(range(201)))


def test_items_move_caps_item_ids():
    with pytest.raises(ValidationError):
        ItemsMove(dst_list_id=1, item_ids=list(range(201)))


def test_create_request_caps_requested_seasons():
    with pytest.raises(ValidationError):
        CreateRequest(
            tmdb_id=1, media_type="movie", title="t",
            requested_seasons=list(range(101)),
        )


def test_create_event_caps_invitees():
    with pytest.raises(ValidationError):
        CreateMKEvent(
            title="t", kind="private",
            tmdb_ids=[MKEventMedia(tmdb_id=1, media_type="movie", title="x")],
            scheduled_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
            invitees=list(range(101)),
        )


def test_create_ticket_caps_selected_seasons():
    with pytest.raises(ValidationError):
        CreateTicket(
            media_title="t", media_type="series", series_emby_id="s1",
            issue_type="other", description="d",
            selected_seasons=[{"season_number": n} for n in range(101)],
        )


def _request(season, episodes="all") -> dict:
    return {"season": season, "episodes": episodes}


def _ticket(season, episodes=None) -> dict:
    return {"season_number": season} | ({} if episodes is None else {"episodes": episodes})


def _read(entry, picked: list) -> list:
    """What is kept of these seasons, sent as the request window or the ticket window does."""
    if entry is _request:
        return CreateRequest(tmdb_id=1, media_type="tv", title="t", requested_seasons=picked).requested_seasons
    return CreateTicket(
        media_title="t", media_type="series", series_emby_id="s1", issue_type="other", description="d",
        selected_seasons=picked,
    ).selected_seasons


_NESTED: list = []
for _ in range(2_000):
    _NESTED = [_NESTED]


@pytest.mark.parametrize("entry", [_request, _ticket])
def test_the_seasons_of_a_request_or_a_ticket_have_one_shape_and_one_size(entry):
    """Every page that lists it gives them back."""
    # A long series, one episode of each season already there; the last one is asked whole.
    picked = [entry(n, list(range(2, 402))) for n in range(1, 16)] + [entry(16)]
    assert _read(entry, picked) == picked

    for forged in (
        entry(1, "x" * 400_000), entry(1, list(range(400_000))), entry(1, _NESTED), entry("x" * 400_000),
        entry(1) | {"note": "x"}, {}, _NESTED, "x" * 400_000,
    ):
        with pytest.raises(ValidationError):
            _read(entry, [forged])


@pytest.mark.parametrize("entry", [_request, _ticket])
def test_seasons_nested_too_deep_to_be_measured_are_too_long(monkeypatch, entry):
    """How deep that is depends on the machine."""
    def _gives_up(_seasons):
        raise RecursionError

    monkeypatch.setattr(_member_picks, "json", SimpleNamespace(dumps=_gives_up))
    with pytest.raises(ValidationError, match="seasons_too_long"):
        _read(entry, [entry(1)])


def test_a_bare_season_number_is_still_a_request():
    assert _read(_request, [1, 2]) == [1, 2]


def test_the_favourite_genres_have_one_limit_wherever_they_are_picked():
    """The first sign-in and the settings save the same list, which the public profile gives back."""
    choices = {"display_name": "Alice", "is_public": True}
    for schema, rest in ((OnboardingChoices, choices), (ProfileUpdate, {})):
        assert len(schema(**rest, favorite_genres=list(range(1, 31))).favorite_genres) == 30
        with pytest.raises(ValidationError):
            schema(**rest, favorite_genres=list(range(1, 32)))


# --- Availability fan-out concurrency cap (the DoS guard) ---

@pytest.mark.asyncio
async def test_completeness_fan_out_is_concurrency_capped(monkeypatch):
    state = {"current": 0, "peak": 0}

    async def fake_check(db, emby_ids, tid, ignored_set):
        state["current"] += 1
        state["peak"] = max(state["peak"], state["current"])
        await asyncio.sleep(0.005)
        state["current"] -= 1
        return availability.AVAILABILITY_FULL

    monkeypatch.setattr(availability, "_check_series_completeness", fake_check)

    jobs = {i: [f"e{i}"] for i in range(40)}
    result = await availability._gather_tv_completeness(jobs, set())

    assert len(result) == 40
    assert all(v == availability.AVAILABILITY_FULL for v in result.values())
    assert state["peak"] <= availability._AVAILABILITY_CONCURRENCY
    assert state["peak"] > 1  # sanity: checks really ran in parallel
