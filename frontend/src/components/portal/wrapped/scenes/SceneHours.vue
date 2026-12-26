<template>
  <SceneFrame :title="title">
    <p class="yst-text yst-rise" :style="{ '--i': 3 }">{{ told }}</p>
    <div
      class="sh"
      data-own
      role="slider"
      tabindex="0"
      :aria-label="$t('portal.wrapped.scenes.hours.pick')"
      aria-valuemin="1"
      :aria-valuemax="cells"
      :aria-valuenow="shown.day * perDay + shown.slot + 1"
      :aria-valuetext="cellText(shown.day, shown.slot)"
      @pointerdown="point"
      @pointermove="point"
      @keydown="onKeydown"
    >
      <template v-for="(slots, day) in week" :key="day">
        <span class="sh-day">{{ weekday(day, 'short') }}</span>
        <span
          v-for="(minutes, slot) in slots"
          :key="slot"
          class="sh-cell"
          :class="{ 'sh-cell--on': picked && picked.day === day && picked.slot === slot }"
          :style="{ '--share': minutes / fullest, '--turn': slot * size * 3 + day * 5 }"
          :data-day="day"
          :data-slot="slot"
        />
      </template>
      <span
        v-for="slot in marks"
        :key="`mark-${slot}`"
        class="sh-mark"
        :style="{ '--at': slot + 2 }"
      >
        {{ hour(slot * size) }}
      </span>
    </div>
  </SceneFrame>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import { useYearWords } from '@/composables/portal/useYearWords'
import { useMobile } from '@/composables/useMobile'
import { fullestHour, groupHours } from '@/utils/portal/yearInReview'

const DAYS = 7
// On a narrow screen, two hours share a square: nothing is left out.
const NARROW_SIZE = 2
const KEY_MOVES = { ArrowRight: 1, ArrowLeft: -1 }

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})

const { t } = useI18n()
const { time, weekday, hour } = useYearWords()
const { isMobile } = useMobile()
const size = computed(() => (isMobile.value ? NARROW_SIZE : 1))
const week = computed(() => groupHours(props.review.hours, size.value))
const perDay = computed(() => week.value[0].length)
const cells = computed(() => DAYS * perDay.value)
const fullest = computed(() => Math.max(...week.value.flat(), 1))
const marks = computed(() => [0, 6, 12, 18].map(at => at / size.value))

const best = computed(() => fullestHour(props.review.hours))
const picked = ref(null)
// The squares are other ones once the page is turned.
watch(size, () => (picked.value = null))
const shown = computed(
  () => picked.value ?? { day: best.value.day, slot: Math.floor(best.value.hour / size.value) },
)
const told = computed(() =>
  picked.value
    ? cellText(picked.value.day, picked.value.slot)
    : t('portal.wrapped.scenes.hours.best', {
        day: weekday(best.value.day),
        hour: hour(best.value.hour),
      }),
)

function cellText(day, slot) {
  return t('portal.wrapped.scenes.hours.hour', {
    day: weekday(day),
    from: hour(slot * size.value),
    to: hour(((slot + 1) * size.value) % 24),
    time: time(week.value[day][slot]),
  })
}

/** A finger slides from one square to the next: it is asked where it is, not where it began. */
function point(event) {
  const cell = document.elementFromPoint(event.clientX, event.clientY)?.closest('.sh-cell')
  if (cell) picked.value = { day: Number(cell.dataset.day), slot: Number(cell.dataset.slot) }
}
function onKeydown(event) {
  const by = KEY_MOVES[event.key]
  if (!by) return
  event.preventDefault()
  event.stopPropagation()
  if (!picked.value) return (picked.value = shown.value)
  const at = (picked.value.day * perDay.value + picked.value.slot + by + cells.value) % cells.value
  picked.value = { day: Math.floor(at / perDay.value), slot: at % perDay.value }
}
</script>

<style scoped>
.sh {
  display: grid;
  grid-template-columns: auto repeat(12, minmax(0, 1fr));
  gap: clamp(3px, 0.4vw, 5px);
  padding: var(--portal-space-1);
  margin: var(--portal-space-5) auto 0;
  touch-action: none;
  border-radius: var(--portal-radius-lg);
}
.sh-day {
  align-self: center;
  padding-right: var(--portal-space-1);
  font-size: var(--portal-text-xs);
  color: var(--portal-year-ink-soft);
  text-align: left;
}
.sh-cell {
  position: relative;
  aspect-ratio: var(--portal-aspect-square);
  overflow: hidden;
  background: var(--portal-year-glass);
  border-radius: 28%;
  animation: sh-pop 0.7s var(--portal-ease-emphasis) calc(var(--turn) * 9ms) both;
}
.sh-cell::after {
  position: absolute;
  inset: 0;
  content: '';
  background: var(--portal-year-hour);
  opacity: var(--share);
}
.sh-cell--on {
  z-index: 1;
  outline: 2px solid var(--portal-year-ink);
}
@keyframes sh-pop {
  from {
    transform: scale(0);
  }
}
.sh-mark {
  grid-row: 8;
  grid-column: var(--at) / span 3;
  font-size: var(--portal-text-xs);
  color: var(--portal-year-ink-soft);
  text-align: left;
  white-space: nowrap;
}
@media (min-width: 768px) {
  .sh {
    grid-template-columns: auto repeat(24, minmax(0, 1fr));
  }
}
@media (max-height: 620px) {
  .sh {
    width: min(100%, 118dvh);
    margin-top: var(--portal-space-3);
  }
}
</style>
