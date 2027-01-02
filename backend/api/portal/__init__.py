"""Portal API — all sub-routers assembled under /api/portal."""
from fastapi import APIRouter, Depends

from api._recalculation import no_recalculation
from api.portal.achievements import router as achievements_router
from api.portal.activity import router as activity_router
from api.portal.admin import router as admin_router
from api.portal.admin_debug import router as admin_debug_router
from api.portal.admin_debug_full_recalc import router as admin_debug_full_recalc_router
from api.portal.admin_debug_trophies import router as admin_debug_trophies_router
from api.portal.admin_debug_watch_xp import router as admin_debug_watch_xp_router
from api.portal.admin_debug_zone import router as admin_debug_zone_router
from api.portal.auth import router as auth_router
from api.portal.availability import router as availability_router
from api.portal.catalog import router as discover_router
from api.portal.chat import router as chat_router
from api.portal.daily_digest import router as daily_digest_router
from api.portal.deps import require_admin
from api.portal.events import router as events_router
from api.portal.featured import router as featured_router
from api.portal.feedback import router as feedback_router
from api.portal.follows import router as follows_router
from api.portal.gdpr import router as gdpr_router
from api.portal.help import (
    admin_router as help_admin_router,
)
from api.portal.help import (
    router as help_router,
)
from api.portal.library import router as available_router
from api.portal.lists import router as lists_router
from api.portal.lists_admin import router as lists_admin_router
from api.portal.maintenance import router as maintenance_router
from api.portal.news import router as news_router
from api.portal.news_activity import router as news_activity_router
from api.portal.notification_settings import (
    router as notification_settings_router,
)
from api.portal.notifications import router as notifications_router
from api.portal.onboarding import router as onboarding_router
from api.portal.polls import router as polls_router
from api.portal.polls_admin import router as polls_admin_router
from api.portal.profile_settings import (
    avatar_router as portal_avatar_router,
)
from api.portal.profile_settings import (
    router as profile_settings_router,
)
from api.portal.profiles import router as profiles_router
from api.portal.push import router as push_router
from api.portal.requests import router as requests_router
from api.portal.social import router as social_router
from api.portal.streak_pauses import router as streak_pauses_router
from api.portal.tickets import router as tickets_router
from api.portal.top20 import router as top20_router
from api.portal.trailers import router as trailers_router
from api.portal.xp_events import router as xp_events_router
from api.portal.year_in_review import router as year_in_review_router

router = APIRouter(prefix="/api/portal")

router.include_router(auth_router)
router.include_router(profiles_router)
router.include_router(onboarding_router)
router.include_router(profile_settings_router)
router.include_router(year_in_review_router)
router.include_router(portal_avatar_router)
router.include_router(requests_router)
router.include_router(tickets_router)
router.include_router(feedback_router)
router.include_router(news_router)
router.include_router(news_activity_router)
router.include_router(polls_router)
router.include_router(polls_admin_router)
router.include_router(achievements_router)
router.include_router(chat_router)
router.include_router(social_router)
router.include_router(follows_router)
router.include_router(lists_router)
router.include_router(lists_admin_router)
router.include_router(events_router)
router.include_router(admin_router)
for debug_router in (admin_debug_router, admin_debug_trophies_router, admin_debug_zone_router, admin_debug_watch_xp_router):
    router.include_router(debug_router, dependencies=[Depends(require_admin), Depends(no_recalculation)])
# Not that one: it would wait for itself.
router.include_router(admin_debug_full_recalc_router)
router.include_router(discover_router)
router.include_router(available_router)
router.include_router(activity_router)
router.include_router(top20_router)
router.include_router(featured_router)
router.include_router(availability_router)
router.include_router(trailers_router)
router.include_router(notifications_router)
router.include_router(notification_settings_router)
router.include_router(push_router)
router.include_router(xp_events_router)
router.include_router(daily_digest_router)
router.include_router(gdpr_router)
router.include_router(maintenance_router)
router.include_router(streak_pauses_router)
router.include_router(help_router)
router.include_router(help_admin_router)
