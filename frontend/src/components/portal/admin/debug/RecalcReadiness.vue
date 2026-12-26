<template>
  <details class="rrd" :open="Boolean(left)">
    <summary ref="titleRef" class="rrd-title">
      {{ $t('portal.admin.debug.recalc.readiness.title') }}
      <span class="rrd-state" :class="left ? 'rrd-left' : 'rrd-ready'">
        {{
          left
            ? $t('portal.admin.debug.recalc.readiness.left', { n: left }, left)
            : $t('portal.admin.debug.recalc.readiness.ready')
        }}
      </span>
    </summary>
    <ul class="rrd-list">
      <li v-for="line in lines" :key="line.id" class="rrd-line" :data-line="line.id">
        <CircleCheck v-if="line.isReady" class="rrd-ready" :size="16" aria-hidden="true" />
        <CircleAlert v-else-if="line.isNeeded" class="rrd-needed" :size="16" aria-hidden="true" />
        <Clock v-else class="rrd-left" :size="16" aria-hidden="true" />
        <span class="rrd-text">{{ line.text }}</span>
        <router-link
          v-if="line.id === LINE.ZONE && !line.isReady"
          class="rrd-link"
          to="/settings?tab=general"
        >
          {{ $t('portal.admin.debug.recalc.readiness.zoneOpen') }}
        </router-link>
        <MkButton
          v-else-if="line.act && !line.isReady"
          variant="ghost"
          size="sm"
          class="mk-touch-mobile"
          :loading="isBusy"
          @click="act(line)"
        >
          {{ line.action }}
        </MkButton>
      </li>
    </ul>
    <p v-if="waits" class="pt-debug-sub">
      {{ $t('portal.admin.debug.recalc.readiness.canWait') }}
    </p>
  </details>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { CircleAlert, CircleCheck, Clock } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { useRecalcPreparation } from '@/composables/portal/useRecalcPreparation'
import { isFocusLost } from '@/utils/lostFocus'
import { localizedNumber } from '@/utils/localizedNumber'

const LINE = Object.freeze({
  ZONE: 'zone',
  PORTAL: 'portal',
  LIBRARIES: 'libraries',
  SERIES: 'series',
  WATCHED: 'watched',
  LANGUAGES: 'languages',
  GONE: 'gone',
  TMDB: 'tmdb',
})

const props = defineProps({
  /** What a recalculation launched now would miss, as the server tells it. */
  readiness: { type: Object, required: true },
})
const emit = defineEmits(['changed'])

const { t } = useI18n()
const text = (key, ...named) => t(`portal.admin.debug.recalc.readiness.${key}`, ...named)
const { isBusy, isScanAsked, closePortal, scanSeries } = useRecalcPreparation(() => emit('changed'))

const titleRef = ref(null)
let hasActed = false
async function act(line) {
  hasActed = await line.act()
}
// The button goes with what it was for: the title of the list keeps the place of the keyboard.
watch(
  () => props.readiness,
  () => {
    if (hasActed && isFocusLost()) titleRef.value.focus()
    hasActed = false
  },
  { flush: 'post' },
)

const counted = (id, left, unknown) => ({
  id,
  isReady: left === 0,
  text:
    left === null
      ? text(unknown)
      : text(`${id}${left ? 'Left' : 'Ready'}`, { n: localizedNumber(left) }, left),
})

const lines = computed(() => {
  const told = props.readiness
  const state = (id, isReady, more) => ({
    id,
    isReady,
    text: text(`${id}${isReady ? 'Ready' : 'Missing'}`),
    ...more,
  })
  return [
    state(LINE.ZONE, told.zone_chosen, { isNeeded: true }),
    state(LINE.PORTAL, told.portal_closed, {
      isNeeded: true,
      act: closePortal,
      action: text('portalClose'),
    }),
    state(LINE.LIBRARIES, told.libraries_known),
    ...(told.has_tmdb
      ? [
          isScanAsked.value && !told.series_scanned
            ? { id: LINE.SERIES, isReady: false, text: text('seriesAsked') }
            : state(LINE.SERIES, told.series_scanned, {
                act: scanSeries,
                action: text('seriesScan'),
              }),
          counted(LINE.WATCHED, told.watched_left),
          counted(LINE.GONE, told.gone_series_left, 'goneUnknown'),
        ]
      : [{ id: LINE.TMDB, isReady: false, text: text('noTmdb') }]),
    counted(LINE.LANGUAGES, told.languages_left),
  ]
})
const left = computed(() => lines.value.filter(line => !line.isReady).length)
const waits = computed(() => lines.value.some(line => !line.isReady && !line.isNeeded))
</script>

<style scoped>
.rrd {
  padding: var(--space-3);
  background: var(--bg-tertiary);
  border-radius: var(--radius-sm);
}
.rrd-title {
  min-height: var(--touch-target);
  align-content: center;
  font-size: var(--text-sm);
  font-weight: var(--font-bold);
  color: var(--text-primary);
  cursor: pointer;
}
.rrd-title:focus-visible,
.rrd-link:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
.rrd-state {
  margin-left: var(--space-2);
}
.rrd-ready {
  color: var(--color-success);
}
.rrd-left {
  color: var(--color-warning);
}
.rrd-needed {
  color: var(--color-error);
}
.rrd-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin: var(--space-2) 0;
  padding: 0;
  list-style: none;
}
.rrd-line {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--space-1) var(--space-2);
  place-items: center start;
}
.rrd-text {
  max-width: 70ch;
  font-size: var(--text-xs);
  line-height: var(--lh-normal);
  color: var(--text-primary);
}
.rrd-line > :nth-child(3) {
  grid-column: 2;
}
.rrd-link {
  display: inline-flex;
  align-items: center;
  min-height: var(--touch-target);
  font-size: var(--text-xs);
  color: var(--accent-200);
  text-decoration: underline;
}
@media (min-width: 768px) {
  .rrd-title,
  .rrd-link {
    min-height: 0;
  }
  .rrd-line {
    grid-template-columns: auto auto minmax(0, 1fr);
  }
  .rrd-line > :nth-child(3) {
    grid-column: auto;
  }
}
</style>
