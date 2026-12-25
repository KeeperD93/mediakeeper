<template>
  <Teleport to="body">
    <div class="pt-evd-overlay" @click.self="$emit('close')">
      <div
        v-if="event"
        ref="panelRef"
        class="pt-evd"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        tabindex="-1"
      >
        <header class="pt-evd-head">
          <div>
            <span class="pt-evd-kind" :class="`pt-evd-kind--${event.kind}`">
              {{ $t(`portal.mkCalendar.kind.${event.kind}`) }}
            </span>
            <span v-if="event.is_terminated" class="pt-evd-kind pt-evd-kind--ended">
              {{ $t('portal.mkEvents.detail.terminated') }}
            </span>
            <span v-else-if="isUnderWay(event, nowTs)" class="pt-evd-kind pt-evd-kind--under-way">
              {{ $t('portal.mkCalendar.underWay') }}
            </span>
            <h2 :id="titleId" class="pt-evd-title">{{ event.title }}</h2>
          </div>
          <button
            type="button"
            class="pt-evd-x"
            :aria-label="$t('common.close')"
            @click="$emit('close')"
          >
            <X :size="20" :stroke-width="2.5" />
          </button>
        </header>

        <div class="pt-evd-body">
          <!-- First: the list below may be long enough to hide it. -->
          <div v-if="removed" class="pt-evd-warn pt-evd-warn--first">
            {{ $t('portal.mkEvents.errors.removed_user') }}
          </div>
          <div class="pt-evd-meta">
            <div class="pt-evd-meta-item">
              <span class="pt-evd-meta-label">{{ $t('portal.mkEvents.detail.scheduled') }}</span>
              <span>{{ formatFull(event.scheduled_at) }}</span>
            </div>
            <div class="pt-evd-meta-item">
              <span class="pt-evd-meta-label">{{ $t('portal.mkEvents.detail.creator') }}</span>
              <span :class="{ 'pt-evd-creator--anon': event.creator_deleted }">
                {{ event.creator_deleted ? $t('portal.common.deletedUser') : event.creator_label }}
              </span>
            </div>
            <div v-if="capacityLabel" class="pt-evd-meta-item">
              <span class="pt-evd-meta-label">{{ $t('portal.mkEvents.detail.capacity') }}</span>
              <span :class="{ 'pt-evd-capacity--full': event.is_full }">
                {{ capacityLabel }}
              </span>
            </div>
          </div>

          <h3 class="pt-evd-section-title">
            {{
              event.tmdb_ids.length > 1
                ? $t('portal.mkEvents.detail.marathonList')
                : $t('portal.mkEvents.detail.media')
            }}
          </h3>
          <div class="pt-evd-medias">
            <div v-for="(m, i) in event.tmdb_ids" :key="i" class="pt-evd-media">
              <img v-if="m.poster_url" :src="m.poster_url" :alt="m.title" />
              <div class="pt-evd-media-info">
                <div class="pt-evd-media-title">{{ m.title }}</div>
                <div class="pt-evd-media-type">
                  {{ isTv(m) ? $t('portal.card.series') : $t('portal.card.movie') }}
                </div>
              </div>
            </div>
          </div>

          <p v-if="event.comment" class="pt-evd-comment">{{ event.comment }}</p>

          <h3 class="pt-evd-section-title">{{ $t('portal.mkEvents.detail.invitees') }}</h3>
          <EventGuestList :event="event" :can-manage="canManage" @remove="removeMember" />

          <div v-if="conflictWarning" class="pt-evd-warn">
            ⚠️ {{ $t('portal.mkEvents.detail.conflictWarning') }}
          </div>
        </div>

        <EventDetailActions
          :event="event"
          :can-manage="canManage"
          :accepted="myStatus === INVITATION_STATUS.ACCEPTED"
          :removed="removed"
          :room-open="roomOpen"
          @close="$emit('close')"
          @enter="enterRoom"
          @cancel="cancelEvent"
          @respond="respond"
        />
      </div>

      <div
        v-else
        ref="panelRef"
        class="pt-evd-loading"
        role="dialog"
        aria-modal="true"
        :aria-label="$t('common.loading')"
        tabindex="-1"
      >
        {{ $t('common.loading') }}
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, onBeforeUnmount, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { useConfirm } from '@/composables/useConfirm'
import { useRouter } from 'vue-router'
import { useRooms } from '@/composables/portal/useRooms'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useNotifications } from '@/composables/portal/useNotifications'
import { useToast } from '@/composables/useToast'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { TOAST_TYPE } from '@/constants/toast'
import EventDetailActions from './EventDetailActions.vue'
import EventGuestList from './EventGuestList.vue'
import {
  EVENT_STATUS,
  INVITATION_STATUS,
  ROOM_OPEN_BEFORE_MS,
  isUnderWay,
} from '@/constants/events'
import { isTv } from '@/constants/media'
import { resolveApiError, resolveScopedError } from '@/composables/useApi'
import { X } from 'lucide-vue-next'
import { localizedDateTime } from '@/utils/datetime'

import '@/assets/styles/portal/event-detail-modal.css'

const router = useRouter()
const { t } = useI18n()
const mkConfirm = useConfirm()
const { showToast } = useToast()

const props = defineProps({
  eventId: { type: Number, required: true },
})
const emit = defineEmits(['close'])

const { getOne, respond: respondSvc, cancel, removeMember: removeMemberSvc } = useRooms()
const { profile } = usePortalAuth()
const { fetchCount } = useNotifications()

const event = ref(null)
const conflictWarning = ref(false)
const panelRef = ref(null)
const titleId = useId()
useFocusTrap({ active: ref(true), containerRef: panelRef, onEscape: () => emit('close') })

const myUserId = computed(() => profile.value?.user_id || profile.value?.id || 0)
const canManage = computed(() => event.value?.creator_user_id === myUserId.value)
const myStatus = computed(() => {
  const inv = event.value?.invitations?.find(i => i.user_id === myUserId.value)
  return inv?.status || null
})
const removed = computed(() => myStatus.value === INVITATION_STATUS.REMOVED)

// Header capacity strip: "Complet" once the event is full, "X places
// restantes / Y" otherwise. The strip is hidden when the serializer
// hasn't populated ``max_participants`` (legacy event) so we never
// show "0 / 0".
const capacityLabel = computed(() => {
  const max = Number(event.value?.max_participants)
  if (!Number.isFinite(max) || max <= 0) return ''
  const accepted = Number(event.value?.accepted_count ?? 0)
  const remaining = Math.max(0, max - accepted)
  if (event.value?.is_full) return t('portal.mkEvents.detail.full')
  return t('portal.mkEvents.detail.remaining', { remaining, total: max }, remaining)
})

// Tick every second so the room button appears the moment T-15 hits.
const nowTs = ref(Date.now())
let tickTimer = null
onMounted(() => {
  tickTimer = setInterval(() => {
    nowTs.value = Date.now()
  }, 1000)
})
onBeforeUnmount(() => {
  if (tickTimer) clearInterval(tickTimer)
})

// Past the backend's ``ROOM_HOURS_PER_TITLE`` cutoff the door slams shut even
// if the status row is still "scheduled" — the serializer surfaces the
// composite flag so we don't have to duplicate the date math here.
const roomOpen = computed(() => {
  if (!event.value || event.value.status !== EVENT_STATUS.SCHEDULED) return false
  if (event.value.is_terminated) return false
  const start = new Date(event.value.scheduled_at).getTime()
  return nowTs.value >= start - ROOM_OPEN_BEFORE_MS
})

function enterRoom() {
  emit('close')
  // Open the cinema room in a NEW tab so the user can keep their
  // current portal page running in the background.
  const url = router.resolve({ name: 'portal-rooms', params: { id: event.value.id } }).href
  window.open(url, '_blank', 'noopener')
}

async function load() {
  event.value = await getOne(props.eventId)
  await nextTick()
  // What held the keyboard may be gone (loading, a button answered): it stays in the window.
  if (document.activeElement === document.body) panelRef.value?.focus()
}

async function open() {
  try {
    await load()
  } catch (err) {
    // Deleted since, or closed to this member: there is nothing to keep on screen.
    console.error('[EventDetailModal.open]', err)
    // Empty for what was already told: too many calls, or a session that is over.
    if (resolveApiError(err.message)) {
      showToast(t('portal.mkEvents.detail.loadFailed'), TOAST_TYPE.WARN)
    }
    emit('close')
  }
}

// The window follows the server, whatever it answered; an event closed since closes it.
async function reload() {
  try {
    await load()
  } catch (err) {
    console.error('[EventDetailModal.reload]', err)
    emit('close')
  }
}

function sayRefused(action, err) {
  console.error(`[EventDetailModal.${action}]`, err)
  showToast(
    resolveScopedError('portal.mkEvents.errors', err.message, 'common.apiError.saveFailed'),
    TOAST_TYPE.WARN,
  )
}

async function respond(decision) {
  try {
    const { conflict } = await respondSvc(props.eventId, decision)
    if (conflict) conflictWarning.value = true
  } catch (err) {
    // The last seat may have gone to someone else while this window was open.
    sayRefused('respond', err)
  }
  await reload()
  fetchCount()
}

async function cancelEvent() {
  const ok = await mkConfirm({
    title: t('common.confirmTitle.cancel'),
    message: t('portal.mkEvents.detail.cancelConfirm'),
    variant: 'warn',
  })
  if (!ok) return
  try {
    await cancel(props.eventId)
    emit('close')
  } catch (err) {
    sayRefused('cancelEvent', err)
    await reload()
  }
}

async function removeMember(userId) {
  try {
    await removeMemberSvc(props.eventId, userId)
  } catch (err) {
    sayRefused('removeMember', err)
  }
  await reload()
}

const formatFull = iso =>
  localizedDateTime(iso, {
    weekday: 'long',
    day: '2-digit',
    month: 'long',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })

onMounted(open)
</script>
