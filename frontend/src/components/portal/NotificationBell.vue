<template>
  <div class="pt-bell-wrap">
    <button
      ref="btnRef"
      class="pt-nav-icon pt-bell"
      :title="$t('portal.notifications.title')"
      :aria-label="$t('portal.notifications.title')"
      aria-haspopup="dialog"
      :aria-expanded="open"
      @click="toggle"
    >
      <Bell :size="20" />
      <span v-if="unread > 0" class="pt-bell-badge">{{ unread > 99 ? '99+' : unread }}</span>
    </button>

    <Teleport to="body">
      <transition name="pt-bell-pop">
        <div
          v-if="open"
          ref="panelRef"
          class="pt-bell-popup"
          :style="popupStyle"
          role="dialog"
          aria-modal="true"
          :aria-labelledby="titleId"
          tabindex="-1"
          @click.stop
        >
          <header class="pt-bell-head">
            <h3 :id="titleId">{{ $t('portal.notifications.title') }}</h3>
          </header>
          <div class="pt-bell-list">
            <div v-if="loading" class="pt-bell-empty">{{ $t('common.loading') }}</div>
            <div v-else-if="!items.length" class="pt-bell-empty">
              {{ $t('portal.notifications.empty') }}
            </div>
            <button
              v-for="n in items"
              :key="n.id"
              class="pt-bell-item"
              :class="{ 'pt-bell-item--unread': !n.read }"
              @click="onClick(n)"
            >
              <component
                :is="iconComponentForNotification(n.type)"
                :size="16"
                :stroke-width="2"
                class="pt-bell-icon"
                aria-hidden="true"
              />
              <div class="pt-bell-body">
                <div class="pt-bell-text">{{ labelForNotification(n, t) }}</div>
                <div class="pt-bell-time">{{ timeAgoForNotification(n.created_at, t) }}</div>
              </div>
            </button>
            <PortalLoadMore :show="hasMore" :loading="loadingMore" @load="loadMore" />
          </div>
        </div>
      </transition>

      <div v-if="open" class="pt-bell-shade" @click="close" />
    </Teleport>

    <EventDetailModal
      v-if="detailEventId"
      :event-id="detailEventId"
      @close="detailEventId = null"
    />
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useNotifications } from '@/composables/portal/useNotifications'
import { useFocusTrap } from '@/composables/useFocusTrap'
import EventDetailModal from './EventDetailModal.vue'
import PortalLoadMore from './PortalLoadMore.vue'
import { NOTIF_TYPE } from '@/constants/notifications'
import { PORTAL_CATEGORY, PORTAL_TAB } from '@/constants/portal'
import {
  iconComponentForNotification,
  labelForNotification,
  timeAgoForNotification,
} from '@/utils/portal/notificationLabel'
import { Bell } from 'lucide-vue-next'
import '@/assets/styles/portal/notification-bell.css'

const router = useRouter()

const { t } = useI18n()
const {
  items,
  unread,
  loading,
  loadingMore,
  hasMore,
  fetchList,
  loadMore,
  markRead,
  markAllRead,
  clearUnreadBadge,
  startPolling,
  stopPolling,
} = useNotifications()

const open = ref(false)
const detailEventId = ref(null)
const btnRef = ref(null)
const panelRef = ref(null)
const popupStyle = ref({})
const titleId = useId()
// Guards the post-await startPolling() in close() from firing after an
// unmount mid-navigation, which would leak the polling interval.
let unmounted = false

// Anchor the popup to the trigger button's rect. The nav has a
// max-width so on wide viewports the bell sits far from the viewport's
// right edge — a static `right: 2rem` drifts the popup away from it.
// On mobile we drop the inline anchoring and let the stylesheet pin
// the panel to both edges — otherwise the computed ``right`` offset
// can push a 90vw panel past the left margin and clip its content.
function computePopupStyle() {
  const el = btnRef.value
  if (!el) return
  if (window.innerWidth <= 640) {
    popupStyle.value = {}
    return
  }
  const rect = el.getBoundingClientRect()
  const rightOffset = Math.max(8, window.innerWidth - rect.right)
  popupStyle.value = {
    top: `${Math.round(rect.bottom + 8)}px`,
    right: `${Math.round(rightOffset)}px`,
  }
}

async function toggle() {
  if (open.value) {
    close()
    return
  }
  open.value = true
  stopPolling()
  // Kick the fetch off synchronously so paging/loading reset before the first
  // render — no stale "load more" button flashes on reopen.
  const pending = fetchList(false)
  await nextTick()
  computePopupStyle()
  await pending
  // Opening clears the badge but keeps per-item unread highlight, so every
  // loaded page still shows what was new; the server sync happens on close.
  clearUnreadBadge()
}
async function close() {
  if (!open.value) return
  open.value = false
  // Closing is the read action: flag everything read server-side first (only
  // when something is still unread), then resume polling so the refreshed
  // count reflects the committed state instead of racing the read-all request.
  if (items.value.some(n => !n.read)) await markAllRead()
  if (!unmounted) startPolling()
}
function onResize() {
  if (open.value) computePopupStyle()
}

async function onClick(n) {
  if (!n.read) await markRead(n.id)
  const p = n.payload || {}
  // Request status notifs open the media detail page.
  if (
    n.type === NOTIF_TYPE.REQUEST_APPROVED ||
    n.type === NOTIF_TYPE.REQUEST_AVAILABLE ||
    n.type === NOTIF_TYPE.REQUEST_REJECTED ||
    n.type === NOTIF_TYPE.REQUEST_SEASON_AVAILABLE
  ) {
    if (p.tmdb_id && p.media_type) {
      close()
      router.push({
        name: PORTAL_TAB.MEDIA_DETAIL,
        params: { type: p.media_type, id: p.tmdb_id },
      })
    }
    return
  }
  // Ticket notifs deep-link to the ticket detail page so the user
  // sees the new reply / status without hunting for it.
  if (
    n.type === NOTIF_TYPE.TICKET_CREATED ||
    n.type === NOTIF_TYPE.TICKET_REPLIED ||
    n.type === NOTIF_TYPE.TICKET_RESOLVED
  ) {
    if (p.ticket_id) {
      close()
      router.push({ name: PORTAL_TAB.TICKET_DETAIL, params: { id: p.ticket_id } })
    }
    return
  }
  // List notifs (your list copied / you were added as contributor) open the
  // lists page — the route has no per-list deep link.
  if (n.type === NOTIF_TYPE.LIST_COPIED || n.type === NOTIF_TYPE.LIST_CONTRIBUTOR_ADDED) {
    close()
    router.push({ name: PORTAL_TAB.LISTS })
    return
  }
  // A title of theirs that landed opens its own page; a batch of them, the
  // lists it came from.
  if (n.type === NOTIF_TYPE.LIST_ITEM_AVAILABLE) {
    close()
    router.push(
      p.tmdb_id && p.media_type
        ? { name: PORTAL_TAB.MEDIA_DETAIL, params: { type: p.media_type, id: p.tmdb_id } }
        : { name: PORTAL_TAB.LISTS },
    )
    return
  }
  // Genre arrivals open the browse page that lists what the library just got.
  if (n.type === NOTIF_TYPE.FAVORITE_GENRE_ADDED) {
    close()
    router.push({
      name: PORTAL_TAB.CATEGORY,
      params: { type: PORTAL_CATEGORY.RECENTLY_ADDED },
    })
    return
  }
  // Progression notifs open the member's own profile, where the trophy wall
  // and the level bar live; neither has a page of its own to deep-link to.
  if (
    n.type === NOTIF_TYPE.ACHIEVEMENT_UNLOCKED ||
    n.type === NOTIF_TYPE.LEVEL_UP ||
    n.type === NOTIF_TYPE.STREAK_AT_RISK
  ) {
    close()
    router.push({ name: PORTAL_TAB.ME })
    return
  }
  // Ranking notifs open the leaderboard, where the standing they speak of is.
  if (n.type === NOTIF_TYPE.LEADERBOARD_TOP3 || n.type === NOTIF_TYPE.LEADERBOARD_MONTH) {
    close()
    router.push({ name: PORTAL_TAB.LEADERBOARD })
    return
  }
  // A running boost is told in full by today's digest, on the home page.
  if (n.type === NOTIF_TYPE.XP_BOOST_STARTED) {
    close()
    router.push({ name: PORTAL_TAB.HOME })
    return
  }
  const eid = p.event_id
  if (!eid) return
  // Room-open notif jumps directly to the cinema room. Everything
  // else opens the detail modal.
  if (n.type === NOTIF_TYPE.EVENT_ROOM_OPEN) {
    close()
    router.push({ name: PORTAL_TAB.ROOM, params: { id: eid } })
    return
  }
  detailEventId.value = eid
  close()
}

useFocusTrap({
  active: open,
  containerRef: panelRef,
  onEscape: close,
})

onMounted(() => {
  startPolling()
  window.addEventListener('resize', onResize)
  window.addEventListener('scroll', onResize, { passive: true })
})
onBeforeUnmount(() => {
  unmounted = true
  // Best-effort: if the panel is still open (no close() fired — e.g. logout or
  // a programmatic route change), commit the read state so it isn't lost. A
  // hard browser unload (refresh / tab close) does not fire this hook, so the
  // read-all is intentionally not committed then ("read on close" semantics):
  // the notifications simply re-show unread, no data loss.
  if (open.value && items.value.some(n => !n.read)) markAllRead()
  stopPolling()
  window.removeEventListener('resize', onResize)
  window.removeEventListener('scroll', onResize)
})
</script>
