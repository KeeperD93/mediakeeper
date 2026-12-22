"""XP boost event service — active multipliers for grants, running events for the daily digest."""
from collections.abc import Iterable
from datetime import datetime, timezone, tzinfo
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.xp_actions import BOOSTABLE_XP_ACTIONS
from core.datetimes import assume_utc
from models.playback_stats import LibraryCache
from models.portal.xp_boost import XpBoostEvent
from services.instance_time import to_local

# What Emby calls a library of movies or of series: both hold titles watch XP pays.
WATCHABLE_COLLECTION_TYPES = ("movies", "tvshows")


async def _running_events(db: AsyncSession, now: datetime) -> list[XpBoostEvent]:
    """Enabled events whose window holds ``now``, the first to end first."""
    return (await db.execute(
        select(XpBoostEvent).where(
            XpBoostEvent.enabled == True,  # noqa: E712
            XpBoostEvent.starts_at <= now,
            XpBoostEvent.ends_at >= now,
        ).order_by(XpBoostEvent.ends_at, XpBoostEvent.id)
    )).scalars().all()


def _limited_to(ev: XpBoostEvent) -> list[str] | None:
    """The actions an event is limited to, in the admin's order; None when it has no filter."""
    if not ev.action_filter:
        return None
    return list(dict.fromkeys(a.strip() for a in ev.action_filter.split(",") if a.strip()))


def limited_to_libraries(ev) -> list[str] | None:
    """The Emby ids of the libraries an event is limited to, in the admin's order;
    None when it covers the titles of every library.

    ``ev``: a stored event, or the frozen copy a recalculation reads.
    """
    libraries = (ev.title_criteria or {}).get("libraries") or ()
    return list(dict.fromkeys(str(lib_id) for lib_id in libraries if lib_id)) or None


async def load_library_ids(db: AsyncSession) -> dict[str, str]:
    """The Emby id of each known library, by the name Emby gives it."""
    rows = (await db.execute(select(LibraryCache.name, LibraryCache.lib_id))).all()
    return {row.name: str(row.lib_id) for row in rows if row.name and row.lib_id}


async def load_library_names(db: AsyncSession) -> dict[str, str]:
    """The name of each known library, by its Emby id: how a bonus names the libraries
    it is limited to."""
    rows = (await db.execute(select(LibraryCache.lib_id, LibraryCache.name))).all()
    return {str(row.lib_id): row.name for row in rows if row.lib_id and row.name}


def library_id_of(libraries: dict[str, str], library_name: str | None) -> str | None:
    """The Emby id of the library a title was watched in, from the name kept on it.

    A watched title keeps the Emby library's own name, the one ``library_cache``
    holds. Any other name is a sub-folder the collector could not match to a
    library, and no library bonus covers it.
    """
    return libraries.get(library_name) if library_name else None


def event_applies(ev: XpBoostEvent, action: str, at: datetime, library_id: str | None = None) -> bool:
    """Whether ``ev`` covers ``at`` (aware) for ``action``, enabled or not.

    ``library_id``: the Emby library of the title watched, for an event limited to
    some. None stands for every grant without one — an action outside watching, a
    title whose library is unknown — and no such event covers it.
    """
    if not _parse_dt(ev.starts_at) <= at <= _parse_dt(ev.ends_at):
        return False
    actions = _limited_to(ev)
    if actions is not None and action not in actions:
        return False
    libraries = limited_to_libraries(ev)
    return libraries is None or (library_id is not None and library_id in libraries)


def multiplier_at(
    events: Iterable[XpBoostEvent], action: str, at: datetime, library_id: str | None = None,
) -> float:
    """Combined multiplier of the enabled ``events`` covering ``at`` (aware) for ``action``.

    Overlapping events multiply together; 1.0 when none applies.
    """
    # Decimal: in floats, 1.15 × 1.5 falls just under 1.725 and a half would round down.
    multiplier = Decimal(1)
    for ev in events:
        if ev.enabled and event_applies(ev, action, at, library_id):
            multiplier *= Decimal(str(ev.multiplier or 1.0))
    return float(multiplier)


def boosted_xp(xp: int, multiplier: float) -> int:
    """``xp`` with a bonus multiplier applied, halves rounded up, as every grant writes it."""
    if multiplier == 1.0:
        return xp
    # The multiplier as typed (2.3, not 2.29999…): 25 × 2.3 is 57.5 and pays 58.
    return int((xp * Decimal(str(multiplier))).quantize(Decimal(1), rounding=ROUND_HALF_UP))


async def get_active_multiplier(
    db: AsyncSession, action: str, at: datetime | None = None,
    library_name: str | None = None, library_id: str | None = None,
) -> float:
    """Combined multiplier of the events active at ``at`` (aware, now by default) for ``action``.

    ``library_id``: the library of the title watched, kept on it since a rename of
    that library leaves its name behind. ``library_name`` answers for the titles
    recorded before the id was kept, and is then matched against the current names —
    which is exactly what a rename breaks. The libraries are read only when an event
    running then is limited to some, and never when the id is already known.
    """
    at = at or datetime.now(timezone.utc)
    events = await _running_events(db, at)
    if library_id is None and library_name and any(limited_to_libraries(ev) for ev in events):
        library_id = library_id_of(await load_library_ids(db), library_name)
    return multiplier_at(events, action, at, library_id)


async def paying_boosts(
    db: AsyncSession, events: Iterable[XpBoostEvent],
) -> list[tuple[XpBoostEvent, list[str], list[str]]]:
    """The ``events`` that can pay something, the only ones worth telling members about,
    each with the actions and the names of the libraries it is limited to.

    Empty actions mean every action counts, and empty libraries every library. The
    names are read only when an event is limited to some.
    """
    events = list(events)
    names = (
        await load_library_names(db)
        if any(limited_to_libraries(ev) for ev in events) else {}
    )
    paying = []
    for ev in events:
        only_actions = _limited_to(ev)
        actions = [action for action in only_actions or () if action in BOOSTABLE_XP_ACTIONS]
        if only_actions is not None and not actions:
            continue  # only separators, or actions that have stopped earning anything
        only_libraries = limited_to_libraries(ev)
        libraries = [names[lib_id] for lib_id in only_libraries or () if lib_id in names]
        if only_libraries and not libraries:
            continue  # every library it named is gone
        paying.append((ev, actions, libraries))
    return paying


async def active_boosts(db: AsyncSession, now: datetime, zone: tzinfo) -> list[dict]:
    """The events running at ``now`` as the daily digest lists them (``paying_boosts``).
    ``ends_local`` is the end on the clock of ``zone``, without offset, shown as is to
    every viewer."""
    boosts = []
    for ev, actions, libraries in await paying_boosts(db, await _running_events(db, now)):
        ends = _parse_dt(ev.ends_at)
        boosts.append({
            "id": ev.id,
            "name": ev.name,
            "description": ev.description,
            "multiplier": ev.multiplier,
            "ends_at": ends.isoformat(timespec="seconds"),
            "ends_local": to_local(ends, zone).replace(tzinfo=None).isoformat(timespec="seconds"),
            "actions": actions,
            "libraries": libraries,
        })
    return boosts


async def boost_libraries(db: AsyncSession) -> list[dict]:
    """The libraries a bonus can be limited to, by name: those that hold movies or
    episodes. A library Emby calls one of the two counts even before its hourly
    count ran, and one of another kind counts once it holds some (home videos)."""
    rows = (await db.execute(
        select(LibraryCache.lib_id, LibraryCache.name).where(
            or_(
                LibraryCache.collection_type.in_(WATCHABLE_COLLECTION_TYPES),
                LibraryCache.count_movies > 0,
                LibraryCache.count_episodes > 0,
            )
        ).order_by(LibraryCache.name)
    )).all()
    return [{"id": str(row.lib_id), "name": row.name} for row in rows if row.lib_id and row.name]


async def list_events(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(
        select(XpBoostEvent).order_by(XpBoostEvent.starts_at.desc())
    )).scalars().all()
    now = datetime.now(timezone.utc)
    return [_serialize(ev, now) for ev in rows]


def _clean_criteria(criteria: dict | None) -> dict | None:
    """The title criteria as they are kept: library ids deduplicated, nothing empty.
    None when none is left, so an event covering every title holds no criteria at
    all. The criteria to come (genres, release years, language) clean up here too.
    """
    libraries = list(dict.fromkeys(
        stripped for lib_id in (criteria or {}).get("libraries") or ()
        if (stripped := str(lib_id).strip())
    ))
    return {"libraries": libraries} if libraries else None


async def create_event(db: AsyncSession, payload: dict) -> dict:
    ev = XpBoostEvent(
        name=payload["name"],
        description=payload.get("description"),
        multiplier=float(payload.get("multiplier", 2.0)),
        starts_at=_parse_dt(payload["starts_at"]),
        ends_at=_parse_dt(payload["ends_at"]),
        action_filter=payload.get("action_filter") or None,
        title_criteria=_clean_criteria(payload.get("title_criteria")),
        enabled=bool(payload.get("enabled", True)),
    )
    db.add(ev)
    await db.commit()
    await db.refresh(ev)
    return _serialize(ev, datetime.now(timezone.utc))


async def get_event(db: AsyncSession, event_id: int) -> XpBoostEvent | None:
    return await db.get(XpBoostEvent, event_id)


async def update_event(db: AsyncSession, event_id: int, payload: dict) -> dict | None:
    ev = await db.get(XpBoostEvent, event_id)
    if not ev:
        return None
    # Validate the effective window: a single-field date edit must be checked
    # against the stored bound it isn't replacing, not skipped. Both sides go
    # through _parse_dt so a tz-naive stored value can't break the comparison.
    new_start = _parse_dt(payload["starts_at"] if "starts_at" in payload else ev.starts_at)
    new_end = _parse_dt(payload["ends_at"] if "ends_at" in payload else ev.ends_at)
    if ("starts_at" in payload or "ends_at" in payload) and new_end <= new_start:
        raise ValueError("ends_at must be after starts_at")
    for field in ("name", "description", "action_filter"):
        if field in payload:
            setattr(ev, field, payload[field] or None)
    if "title_criteria" in payload:
        ev.title_criteria = _clean_criteria(payload["title_criteria"])
    if "multiplier" in payload:
        ev.multiplier = float(payload["multiplier"])
    ev.starts_at = new_start
    ev.ends_at = new_end
    if "enabled" in payload:
        ev.enabled = bool(payload["enabled"])
    await db.commit()
    await db.refresh(ev)
    return _serialize(ev, datetime.now(timezone.utc))


async def delete_event(db: AsyncSession, event_id: int) -> bool:
    ev = await db.get(XpBoostEvent, event_id)
    if not ev:
        return False
    await db.delete(ev)
    await db.commit()
    return True


def _parse_dt(value) -> datetime:
    if isinstance(value, datetime):
        return assume_utc(value)
    s = str(value).rstrip("Z")
    dt = datetime.fromisoformat(s)
    return assume_utc(dt)


def _serialize(ev: XpBoostEvent, now: datetime) -> dict:
    starts = _parse_dt(ev.starts_at) if ev.starts_at else None
    ends = _parse_dt(ev.ends_at) if ev.ends_at else None
    is_active = bool(
        ev.enabled and starts and starts <= now and ends and ends >= now
    )
    return {
        "id": ev.id,
        "name": ev.name,
        "description": ev.description,
        "multiplier": ev.multiplier,
        "starts_at": starts.isoformat() if starts else None,
        "ends_at": ends.isoformat() if ends else None,
        "action_filter": ev.action_filter,
        "title_criteria": ev.title_criteria or None,
        "enabled": ev.enabled,
        "is_active": is_active,
        "created_at": ev.created_at.isoformat() if ev.created_at else None,
    }
