"""Journal of the country of the instance, which two routes can change."""
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from api._portal_admin_users_helpers import client_ip, client_ua
from models.user import User
from services.instance_country import get_instance_country
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import ACTION_SYSTEM_COUNTRY_CHANGED


async def trace_country(db: AsyncSession, request: Request, admin: User, country: str) -> None:
    """Note a change to ``country``. The caller saves it, and commits the two together."""
    previous = await get_instance_country(db)
    if country == previous:
        return
    await record_audit(
        db,
        admin_user_id=admin.id,
        target_user_id=None,
        action=ACTION_SYSTEM_COUNTRY_CHANGED,
        payload={"from": previous or None, "to": country or None},
        ip=client_ip(request),
        user_agent=client_ua(request),
        commit=False,
    )
