<template>
  <Teleport to="body">
    <transition name="pt-evb">
      <div
        v-if="visible && currentEvent"
        class="pt-evb"
        :class="{ 'pt-evb--still': behindWindow }"
        :style="{ top: `${navOffset}px` }"
      >
        <div class="pt-evb-marquee">
          <div class="pt-evb-content">
            <span class="pt-evb-label">🎬 {{ $t('portal.mkEvents.banner.label') }}</span>
            <span class="pt-evb-sep">·</span>
            <strong class="pt-evb-title">{{ currentEvent.title }}</strong>
            <span class="pt-evb-sep">·</span>
            <span>{{ formatFull(currentEvent.scheduled_at) }}</span>
            <template v-if="participantList">
              <span class="pt-evb-sep">·</span>
              <span>{{ $t('portal.mkEvents.banner.with') }} {{ participantList }}</span>
            </template>
          </div>
        </div>
      </div>
    </transition>
  </Teleport>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRooms } from '@/composables/portal/useRooms'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { isKeyboardTrapped } from '@/composables/useFocusTrap'
import { EVENT_STATUS, INVITATION_STATUS } from '@/constants/events'
import { localizedDateTime } from '@/utils/datetime'

// Cycles through the user's upcoming events:
//   - Show the current event for ~30 seconds (one full marquee pass)
//   - Hide
//   - Wait 5 minutes
//   - Show the next event in the queue
//
// "Visible to me" = events I created OR accepted, status=scheduled,
// scheduled_at in the future. Public events I haven't accepted are
// excluded so the banner doesn't spam everyone with random events.
const { events, fetchAll } = useRooms()
const { profile } = usePortalAuth()

const visible = ref(false)
const queueIdx = ref(0)
const navOffset = ref(0)
let cycleTimer = null
let refreshTimer = null

// The banner sits flush against the portal nav's bottom edge. The nav
// has a fixed position but a responsive height (tabs collapse, solid
// mode adds a border) — measure it instead of hard-coding. When the
// GDPR deletion banner is also mounted, this banner stacks underneath
// it: take the lowest bottom edge between nav and the deletion banner
// so neither overlaps.
function measureNav() {
  const nav = document.querySelector('.pt-nav')
  const navBottom = nav ? Math.round(nav.getBoundingClientRect().bottom) : 0
  const dpb = document.querySelector('.pt-dpb')
  const dpbBottom = dpb ? Math.round(dpb.getBoundingClientRect().bottom) : 0
  navOffset.value = Math.max(navBottom, dpbBottom)
}

// measureNav reads two bounding boxes, which forces the browser to lay the
// page out. Scrolling, resizing and the observers below can all ask for it
// many times in one frame: ask once.
let measureFrame = 0
function queueMeasureNav() {
  if (measureFrame) return
  measureFrame = requestAnimationFrame(() => {
    measureFrame = 0
    measureNav()
  })
}

const SHOW_MS = 30000
const HIDE_MS = 5 * 60 * 1000

const myEvents = computed(() => {
  const uid = profile.value?.user_id || profile.value?.id
  if (!uid) return []
  const now = Date.now()
  return events.value
    .filter(e => e.status === EVENT_STATUS.SCHEDULED)
    .filter(e => new Date(e.scheduled_at).getTime() > now)
    .filter(e =>
      e.invitations?.some(
        i =>
          i.user_id === uid &&
          (i.status === INVITATION_STATUS.ACCEPTED || e.creator_user_id === uid),
      ),
    )
    .sort((a, b) => new Date(a.scheduled_at) - new Date(b.scheduled_at))
})

const currentEvent = computed(() => {
  if (!myEvents.value.length) return null
  return myEvents.value[queueIdx.value % myEvents.value.length]
})

const participantList = computed(() => {
  const ev = currentEvent.value
  if (!ev) return ''
  const accepted = ev.invitations?.filter(i => i.status === INVITATION_STATUS.ACCEPTED) || []
  const names = accepted.slice(0, 4).map(i => i.username)
  if (accepted.length > 4) names.push(`+${accepted.length - 4}`)
  return names.join(', ')
})

// Behind an open window the text stops, and its time on screen with it: whoever closes
// the window reads the rest.
const behindWindow = computed(isKeyboardTrapped)
let leftMs = 0
let runningSince = 0

function runDown() {
  runningSince = Date.now()
  cycleTimer = setTimeout(hide, leftMs)
}

function showOnce() {
  // Asked twice for the first events, by their arrival and by the mount: one cycle.
  clearTimeout(cycleTimer)
  cycleTimer = null
  if (!myEvents.value.length) return
  visible.value = true
  leftMs = SHOW_MS
  if (!behindWindow.value) runDown()
}

function hide() {
  visible.value = false
  queueIdx.value = (queueIdx.value + 1) % (myEvents.value.length || 1)
  cycleTimer = setTimeout(showOnce, HIDE_MS)
}

watch(behindWindow, behind => {
  if (!visible.value) return
  if (!behind) return runDown()
  clearTimeout(cycleTimer)
  leftMs -= Date.now() - runningSince
})

watch(
  () => myEvents.value.length,
  n => {
    if (n > 0 && !visible.value && !cycleTimer) showOnce()
  },
)

let navObserver = null
let dpbObserver = null
let bodyObserver = null
onMounted(async () => {
  measureNav()
  window.addEventListener('resize', queueMeasureNav)
  window.addEventListener('scroll', queueMeasureNav, { passive: true })
  const nav = document.querySelector('.pt-nav')
  if (nav && typeof ResizeObserver !== 'undefined') {
    navObserver = new ResizeObserver(queueMeasureNav)
    navObserver.observe(nav)
  }
  // The deletion banner is teleported to <body> and only mounts when
  // the user has a pending deletion — wait for it to appear before
  // observing it. A MutationObserver on <body> picks up the late mount
  // (and unmount) and re-runs measureNav.
  if (typeof MutationObserver !== 'undefined') {
    bodyObserver = new MutationObserver(() => {
      queueMeasureNav()
      const dpb = document.querySelector('.pt-dpb')
      if (dpb && !dpbObserver && typeof ResizeObserver !== 'undefined') {
        dpbObserver = new ResizeObserver(queueMeasureNav)
        dpbObserver.observe(dpb)
      }
    })
    // Direct children only: the banner is teleported straight into <body>, so
    // watching the whole subtree just woke this up on every card the portal
    // home renders — a tenth of its loading time on a modest phone.
    bodyObserver.observe(document.body, { childList: true })
  }
  await fetchAll()
  if (myEvents.value.length) showOnce()
  // Refresh the upcoming list every 2 minutes so newly created or
  // cancelled events propagate without a full reload.
  refreshTimer = setInterval(fetchAll, 2 * 60 * 1000)
})

onBeforeUnmount(() => {
  if (cycleTimer) clearTimeout(cycleTimer)
  if (refreshTimer) clearInterval(refreshTimer)
  if (measureFrame) cancelAnimationFrame(measureFrame)
  window.removeEventListener('resize', queueMeasureNav)
  window.removeEventListener('scroll', queueMeasureNav)
  if (navObserver) navObserver.disconnect()
  if (dpbObserver) dpbObserver.disconnect()
  if (bodyObserver) bodyObserver.disconnect()
})

function formatFull(iso) {
  if (!iso) return ''
  try {
    return localizedDateTime(new Date(iso), {
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return iso
  }
}
</script>

<style scoped>
.pt-evb {
  position: fixed;
  left: 0;
  right: 0;
  z-index: 99;
  background: transparent;
  color: var(--portal-text-primary);
  height: 28px;
  display: flex;
  align-items: center;
  overflow: hidden;
  pointer-events: none;
  border-top: 1px solid var(--portal-border-subtle);
  border-bottom: 1px solid var(--portal-border-subtle);
  text-shadow:
    0 1px 3px rgb(0, 0, 0, 0.75),
    0 0 10px rgb(0, 0, 0, 0.4);
}
.pt-evb-marquee {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  white-space: nowrap;
}
.pt-evb-content {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  left: 100%;
  font-size: var(--portal-text-xs);
  font-weight: var(--portal-font-regular);
  letter-spacing: var(--portal-tracking-wide);
  white-space: nowrap;
  animation: pt-evb-scroll 30s linear forwards;
  display: flex;
  align-items: center;
  gap: 0.55rem;
  color: var(--portal-text-body);
}
.pt-evb--still .pt-evb-content {
  animation-play-state: paused;
}
.pt-evb-label {
  text-transform: uppercase;
  letter-spacing: var(--portal-tracking-eyebrow);
  font-size: var(--portal-text-2xs);
  font-weight: var(--portal-font-bold);
  color: rgb(255, 255, 255, 0.65);
}
.pt-evb-sep {
  color: var(--portal-text-muted);
  font-weight: 400;
}
.pt-evb-title {
  font-weight: var(--portal-font-bold);
  color: var(--portal-text-primary);
}
@keyframes pt-evb-scroll {
  from {
    transform: translate(0, -50%);
  }
  to {
    transform: translate(calc(-100vw - 100%), -50%);
  }
}

.pt-evb-enter-active,
.pt-evb-leave-active {
  transition:
    transform 0.4s ease,
    opacity var(--portal-dur-slow) ease;
}
.pt-evb-enter-from,
.pt-evb-leave-to {
  transform: translateY(-100%);
  opacity: 0;
}

@media (prefers-reduced-motion: reduce) {
  .pt-evb-content {
    /* No marquee: park the event text statically at the start of the bar
       instead of leaving it off-screen at left: 100% (where the animation
       would otherwise be the only thing sweeping it into view). The bar is
       pointer-events: none, so a too-long line simply clips after the
       title/date rather than scrolling. */
    left: 0;
    padding-inline: 0.75rem;
    animation: none;
  }
  .pt-evb-enter-active,
  .pt-evb-leave-active {
    transition: opacity var(--portal-dur-slow) ease;
  }
  .pt-evb-enter-from,
  .pt-evb-leave-to {
    transform: none;
    opacity: 0;
  }
}
</style>
