<template>
  <div
    class="mk-mediacard"
    :class="{ 'mk-mediacard--fill': fill }"
    :style="{ '--mk-poster-base-w': width }"
    @click="onCardClick"
    @focusin="onFocusIn"
  >
    <RouterLink v-if="detailRoute" :to="detailRoute" class="mk-mediacard__open sr-only">
      {{ title }}
    </RouterLink>
    <PosterCard
      :title="title"
      :image="image"
      :year="year"
      :duration="duration"
      :rating="rating"
      :status="status"
      :count="count"
      :availability="availability"
      :is-new="isNewOnEmby"
      :blacklisted="isBlacklisted"
      :show-blacklist="isAdmin"
      :rank="rank"
      :tooltip="tooltip"
      @play="onPlay"
      @request="onRequest"
      @toggle-bookmark="onBookmark"
      @toggle-blacklist="onBlacklist"
    />
    <!-- Mounted on demand. Measurement found no cost in the closed overlays
         this replaced; it is simply less code doing nothing. -->
    <AddToListOverlay v-if="addToListOpen" open :media="item" @close="addToListOpen = false" />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import PosterCard from '@/components/portal/PosterCard.vue'
import AddToListOverlay from '@/components/portal/lists/AddToListOverlay.vue'
import { useMediaCardState } from '@/composables/portal/useMediaCardState'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { MEDIA_TYPE } from '@/constants/media'
import { PORTAL_TAB, POSTER_STATUS, WATCH_STATUS } from '@/constants/portal'
import { REQUEST_STATUS } from '@/constants/requests'
import { USER_ROLE } from '@/constants/auth'
import { formatRuntime } from '@/utils/format'
import { canRequest } from '@/utils/portal/requestEligibility'
import { safeHref } from '@/utils/safeUrl'

const props = defineProps({
  item: { type: Object, required: true },
  // Kept for API compatibility with existing callsites — currently a no-op
  // because the PosterCard panel already surfaces title + year on hover.
  showInfo: { type: Boolean, default: false },
  width: { type: String, default: '185px' },
  // Forwarded to PosterCard. Only Top20 cards pass a rank today (1-3).
  rank: { type: Number, default: null },
  // Tells the card to stretch to its grid cell instead of honouring
  // ``width``. Used by the Discover-style pages that drive the column
  // count themselves and need each poster to fill its 1fr track.
  fill: { type: Boolean, default: false },
})

const emit = defineEmits(['select', 'request', 'addToList'])

const addToListOpen = ref(false)

const { profile } = usePortalAuth()
const isAdmin = computed(() => profile.value?.role === USER_ROLE.ADMIN)

const {
  availData,
  reqStatus,
  retryCount,
  isNewOnEmby,
  displayedReqStatus,
  postitTooltip,
  watchedTooltip,
  reqStatusTooltip,
  newRibbonTooltip,
} = useMediaCardState(props)

const title = computed(() => props.item?.title || '')
// Without a TMDB number, `id` is the one of the media server: it would open another title.
const detailRoute = computed(
  () =>
    props.item?.tmdb_id && {
      name: PORTAL_TAB.MEDIA_DETAIL,
      params: { type: props.item.media_type || MEDIA_TYPE.MOVIE, id: props.item.tmdb_id },
    },
)
const image = computed(() => props.item?.poster_url || props.item?.poster || null)

// Year derivation — items expose either an already-extracted ``year``
// (Top 20, Emby recent, request rows) or a raw release date. We slice
// the first 4 chars so the value lands as the string '2024' regardless
// of the date format (ISO or partial).
const year = computed(() => {
  if (props.item?.year) return String(props.item.year)
  const raw = props.item?.release_date || props.item?.first_air_date || props.item?.date_created
  if (raw && typeof raw === 'string' && raw.length >= 4) return raw.slice(0, 4)
  return ''
})

// Duration label — runtime is in minutes. Items missing the field
// produce an empty string, which the PosterCard meta line elides
// (no orphan ' · ' separator).
const duration = computed(() => formatRuntime(props.item?.runtime || props.item?.duration || 0))

// TMDB rating (vote_average, 0-10) — present on every normalized payload
// as ``vote``. PosterCard renders it as a star + percentage on hover.
const rating = computed(() => props.item?.vote || 0)

const isBlacklisted = computed(() => displayedReqStatus.value === POSTER_STATUS.BLACKLISTED)

const availability = computed(() => availData.value?.availability || null)

// Single status key for the PosterCard ribbon, picked by priority:
//   1) playback state (in_progress / watched)
//   2) request lifecycle (rejected / pending / approved)
//   3) blacklist flag
// Anything else yields null and PosterCard shows no ribbon.
const status = computed(() => {
  const it = props.item
  if (it?.watch_status === WATCH_STATUS.IN_PROGRESS) return POSTER_STATUS.IN_PROGRESS
  if (it?.watched_at) return POSTER_STATUS.WATCHED
  const rs = reqStatus.value?.status
  if (rs === REQUEST_STATUS.REJECTED) return POSTER_STATUS.REJECTED
  if (rs === REQUEST_STATUS.PENDING) return POSTER_STATUS.PENDING
  if (rs === REQUEST_STATUS.APPROVED) return POSTER_STATUS.APPROVED
  if (isBlacklisted.value) return POSTER_STATUS.BLACKLISTED
  return null
})

const count = computed(() => {
  if (status.value === POSTER_STATUS.REJECTED || status.value === POSTER_STATUS.PENDING) {
    return (retryCount.value || 0) + 1
  }
  return 1
})

// Pick the tooltip flavour that matches the active ribbon. The NEW
// ribbon wins over status (PosterCard renders it with `v-if="isNew"`),
// then watch states fall back on the playback date, pending uses the
// postit (requester + date), and admin transitions use the updated /
// requested date.
const tooltip = computed(() => {
  if (isNewOnEmby.value) return newRibbonTooltip.value
  const s = status.value
  if (s === POSTER_STATUS.WATCHED || s === POSTER_STATUS.IN_PROGRESS) return watchedTooltip.value
  if (s === POSTER_STATUS.PENDING) return postitTooltip.value
  if (
    s === POSTER_STATUS.APPROVED ||
    s === POSTER_STATUS.REJECTED ||
    s === POSTER_STATUS.BLACKLISTED
  )
    return reqStatusTooltip.value
  return ''
})

function onCardClick(e) {
  // Ignore clicks that originated from an interactive child (PosterCard
  // buttons or links). Selection only fires when the user clicks the
  // poster artwork itself.
  if (e.target.closest('button, a')) return
  emit('select', props.item)
}

// The browser is content once a strip of the poster shows. A click of the mouse scrolls nothing.
function onFocusIn(e) {
  if (!e.target.matches(':focus-visible')) return
  e.currentTarget.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}

function onPlay() {
  const url = safeHref(availData.value?.emby_url)
  if (!url) return
  window.open(url, '_blank', 'noopener,noreferrer')
}

function onRequest() {
  // Same rule as the detail page: a pending / approved request is frozen
  // (PosterCard already mutes its button for those).
  if (!canRequest(reqStatus.value?.status, availability.value)) return
  emit('request', props.item)
}

function onBookmark() {
  addToListOpen.value = true
  emit('addToList', props.item)
}

// TODO post-v1.0 — wire to blacklist endpoint once admin moderation lands.
function onBlacklist() {}
</script>

<style scoped>
.mk-mediacard {
  position: relative; /* holds its sr-only link */
  display: inline-block;
  flex-shrink: 0;
  cursor: pointer;
  /* Left clear by a scroll to the poster: the bars of the page above and below, and on the
     right what a row may take back when it settles on the nearest poster. */
  scroll-margin-block: calc(var(--portal-space-12) * 2)
    calc(var(--portal-bottom-nav-space) + var(--portal-space-2));
  scroll-margin-inline-end: var(--mk-poster-base-w);
}

/* PosterCard reads --mk-poster-w from its own scope (where it sets a 185px
   default). Project the caller-provided width into that scope via a deep
   selector so callsites that pass width="220px" keep working. */
.mk-mediacard :deep(.mk-poster) {
  --mk-poster-w: var(--mk-poster-base-w, 185px);
}

/* ``fill`` callers (Discover, Search, Person filmography, Collection)
   manage the column count themselves and want each card to occupy
   100 % of its grid track. Bypass the ``--mk-poster-base-w`` cascade
   on both desktop AND the mobile override below so the poster
   genuinely matches its cell — no centred 108 px island inside a
   wider 1fr track on phones. */
.mk-mediacard--fill {
  display: block;
  width: 100%;
}
.mk-mediacard--fill :deep(.mk-poster) {
  --mk-poster-w: 100%;
  width: 100%;
}
/* The 2:3 ratio lives on the art box (not the wrapper) so the wrapper can
   grow to fit the mobile caption below the poster. The <img> is taken out
   of flow (absolute fill) instead of height: 100% so it resolves against the
   aspect-ratio box deterministically across browsers — the in-flow
   height: 100% variant fell back to the natural image aspect on mobile
   Safari/Firefox (ragged rows). */
.mk-mediacard--fill :deep(.mk-poster__art) {
  width: 100%;
  height: auto;
  aspect-ratio: 2 / 3;
}
.mk-mediacard--fill :deep(.mk-poster__art > img) {
  position: absolute;
  inset: 0;
}

@media (max-width: 767px) {
  /* Match the prior MediaCard mobile clamp so callsite-provided widths
     scale down gracefully on phones (≈65% of the desktop width, with a
     108px floor to keep posters readable). */
  .mk-mediacard :deep(.mk-poster) {
    --mk-poster-w: clamp(108px, 30vw, calc(var(--mk-poster-base-w, 185px) * 0.65));
  }
  .mk-mediacard--fill :deep(.mk-poster) {
    --mk-poster-w: 100%;
  }
}
</style>
