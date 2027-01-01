"""Portal push endpoints: the key a browser subscribes with, its box, one test."""
import asyncio

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal._chat_schemas import is_storable
from api.portal.deps import get_current_profile, require_admin
from constants.push import GONE, SENT
from core.database import get_db
from core.i18n import get_request_locale
from core.rate_limit import limiter, portal_user_or_ip_key
from core.url_safety import safe_url
from models.portal.profile import UserProfile
from models.user import User
from services.auth_sessions import hold_portal_session
from services.portal import push
from services.portal.push._label import device_label

router = APIRouter(prefix="/push", tags=["portal-push"])

# The lengths the table holds. PostgreSQL refuses anything longer while SQLite
# would keep it, so the bound belongs here rather than in a production incident.
_ENDPOINT_MAX = 500
_P256DH_MAX = 140
_AUTH_MAX = 40
_LABEL_MAX = 120


class DeviceBox(BaseModel):
    """What a browser hands over once the person allowed notifications."""

    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(..., min_length=1, max_length=_ENDPOINT_MAX)
    p256dh: str = Field(..., min_length=1, max_length=_P256DH_MAX)
    auth: str = Field(..., min_length=1, max_length=_AUTH_MAX)
    label: str | None = Field(None, max_length=_LABEL_MAX)

    @field_validator("endpoint")
    @classmethod
    def _address_is_https(cls, value: str) -> str:
        # The address is sent back out by the server, so it is filtered on the
        # way in as well, not only at send time.
        address = safe_url(value, schemes=["https"])
        if address is None:
            raise ValueError("endpoint_not_https")
        return address

    @field_validator("label")
    @classmethod
    def _label_is_storable(cls, value: str | None) -> str | None:
        if value is not None and not is_storable(value):
            raise ValueError("label_not_storable")
        return value


class DeviceAddress(BaseModel):
    """The address of the device the browser speaks for."""

    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(..., min_length=1, max_length=_ENDPOINT_MAX)


@router.get("/key")
async def read_public_key(
    make: bool = True,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """The public half a browser needs to subscribe, and whether a send can work.

    Generates this instance's pair on the very first call. ``ready`` is false when
    the administrator turned notifications off, or when nothing says who to reach the
    operator at: the member is told rather than left waiting for a message that
    cannot leave. ``mark`` is what a browser they signed out of recognises them by
    (``push.release_device``).

    ``make=false`` only asks for that mark: a pair made now matches none a browser kept, and
    would replace the one every phone knows when it only cannot be read for a while.
    """
    user, _ = up
    keys = await (push.ensure_keys(db) if make else push.read_keys(db))
    if keys is None:
        return {"key": None, "ready": False, "mark": None}
    return {
        "key": keys.public_raw,
        "ready": (await push.ready_keys(db)) is not None,
        "mark": push.account_mark(keys, user.id),
    }


@router.post("/subscribe")
@limiter.limit("20/minute", key_func=portal_user_or_ip_key)
async def subscribe_device(
    request: Request,
    data: DeviceBox,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
    user_agent: str | None = Header(default=None),
):
    """Hold this device for the signed-in account."""
    user, profile = up
    await hold_portal_session(db, profile)
    await push.save_device(
        db,
        user.id,
        endpoint=data.endpoint,
        p256dh=data.p256dh,
        auth=data.auth,
        # Named from what the browser announces when it sends no name of its
        # own, so two of the person's browsers tell apart in their list.
        label=data.label or device_label(user_agent),
    )
    await db.commit()
    return {"ok": True}


@router.post("/unsubscribe")
@limiter.limit("20/minute", key_func=portal_user_or_ip_key)
async def unsubscribe_device(
    request: Request,
    data: DeviceAddress,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Forget this device. 404 when the account holds no such address, which
    also keeps one account from learning about another's devices."""
    user, _ = up
    if not await push.forget_device(db, user.id, endpoint=data.endpoint):
        await db.rollback()
        raise HTTPException(status_code=404, detail="not_found")
    await db.commit()
    return {"ok": True}


@router.post("/held")
@limiter.limit("60/minute", key_func=portal_user_or_ip_key)
async def is_device_held(
    request: Request,
    data: DeviceAddress,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Whether this browser's notifications are the signed-in account's: the browser
    itself cannot tell, its address being the same for whoever uses it."""
    user, _ = up
    return {"held": await push.holds_device(db, user.id, endpoint=data.endpoint)}


@router.post("/release")
@limiter.limit("60/minute", key_func=portal_user_or_ip_key)
async def release_from_the_account_before(
    request: Request,
    data: DeviceAddress,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Somebody is signed in on this browser: the notifications it still gets for another
    account, whose session ran out here, stop. The mark of that account comes back, for
    them to start again with it; ``null`` when there was nothing to stop. So does the key
    the portal signs with, for this browser to see whether it subscribed with another."""
    user, profile = up
    await hold_portal_session(db, profile)
    mark = await push.release_device(db, endpoint=data.endpoint, unless_held_by=user.id)
    await db.commit()
    return {"mark": mark, "key": await push.known_key(db)}


@router.post("/test")
@limiter.limit("5/minute", key_func=portal_user_or_ip_key)
async def send_test_notification(
    request: Request,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
    locale: str = Depends(get_request_locale),
):
    """Push one message to every device the account gets its notifications on, and report
    what happened."""
    user, _ = up
    devices = await push.devices_of(db, user.id)
    if not devices:
        raise HTTPException(status_code=404, detail="no_device")

    keys = await push.ready_keys(db)
    if keys is None:
        # Switched off instance-wide, or no contact to sign with: nothing is
        # attempted, and the caller reads the same "nobody reached" as a failure.
        return {"reached": 0, "gone": 0}

    # Read the columns before the rows are written to below.
    boxes = [(d.endpoint, d.p256dh, d.auth) for d in devices]
    payload = push.message_for(push.TEST, locale, url="/portal")
    # Ends the read transaction, hence hands the connection back: the sends
    # last as long as the slowest device, and must not keep it meanwhile.
    await db.commit()

    async def send(endpoint: str, p256dh: str, auth: str) -> str:
        async with push.place_for(user.id):
            return await push.send_to_device(
                endpoint, p256dh=p256dh, auth=auth, payload=payload, keys=keys
            )

    # Side by side, so that one slow push service does not hold up the others. A
    # device set aside is tried too: taking a test is what brings it back.
    outcomes = await asyncio.gather(*(send(*box) for box in boxes))
    await push.record_outcomes(
        db, [(box[0], outcome) for box, outcome in zip(boxes, outcomes, strict=True)],
    )
    await db.commit()
    return {"reached": outcomes.count(SENT), "gone": outcomes.count(GONE)}


@router.get("/devices")
async def list_devices(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """The devices the account gets its notifications on.

    The push address never leaves the server: it is what lets anyone speak to
    the device, and the person does not need it to recognise their own — the
    browser knows whether it is subscribed by asking itself.
    """
    user, _ = up
    devices = await push.devices_of(db, user.id)
    return {
        "devices": [
            {
                "id": d.id,
                "label": d.device_label,
                "created_at": d.created_at,
                "last_seen_at": d.last_seen_at,
            }
            for d in devices
        ]
    }


@router.delete("/devices/{device_id}")
async def forget_one_device(
    device_id: int,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Forget one device from the account's own list."""
    user, _ = up
    if not await push.forget_device_by_id(db, user.id, device_id=device_id):
        await db.rollback()
        raise HTTPException(status_code=404, detail="not_found")
    await db.commit()
    return {"ok": True}


@router.get("/status")
async def read_chain_status(
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """What an administrator needs to tell why nothing arrives.

    The switch itself is read with the other portal settings; what only this
    route knows is whether the instance holds its keys, whether it has a contact
    to sign with (an instance behind no configured address has none), how many
    devices are subscribed at all, and when a send last failed.
    """
    keys = await push.read_keys(db)
    devices, last_error_at = await push.fleet_overview(db)
    return {
        "keys_ready": keys is not None,
        "contact_ready": bool(keys and keys.subject),
        "devices": devices,
        "last_error_at": last_error_at,
    }
