<template>
  <SceneFrame :title="title">
    <!-- Up and down leave the scene, as everywhere: only the sideways keys go round. -->
    <div
      ref="dial"
      class="sd yst-rise"
      data-own
      role="slider"
      tabindex="0"
      :aria-label="$t('portal.wrapped.scenes.days.pick')"
      aria-valuemin="1"
      :aria-valuemax="review.days.length"
      :aria-valuenow="shown + 1"
      :aria-valuetext="told"
      @pointerdown="point"
      @pointermove="point"
      @keydown="onKeydown"
    >
      <canvas ref="canvas" :width="SIZE" :height="SIZE" aria-hidden="true" />
      <div class="sd-middle">
        <SceneNumber
          :value="total.value"
          class="sd-total"
          :class="{ 'sd-total--long': total.value >= 1000 }"
        />
        <strong>{{ total.unit }}</strong>
        <span class="sd-day">
          {{ picked === null ? $t('portal.wrapped.scenes.days.hint') : told }}
        </span>
      </div>
    </div>
  </SceneFrame>
</template>

<script setup>
import { computed, inject, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import SceneNumber from '@/components/portal/wrapped/scenes/SceneNumber.vue'
import { YEAR_STAGE } from '@/components/portal/wrapped/scenes/yearStageKey'
import { useFrames } from '@/composables/portal/useFrames'
import { useYearWords } from '@/composables/portal/useYearWords'
import { yearToken } from '@/utils/portal/yearToken'

const SIZE = 1100
const RADIUS = 310
const STUB = 8
const REACH = 178
// A day of ten hours would make every other one a stub: a line is measured against one of the
// longest days, and those beyond only go a little further.
const LONG_DAY = 0.95
const FURTHER = 1.15
const FLATTENED = 0.8
const GROWTH = 0.016
const KEY_MOVES = { ArrowRight: 1, ArrowLeft: -1 }

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})

const { t } = useI18n()
const { time, dayOfYear } = useYearWords()
const { calm } = inject(YEAR_STAGE)
const dial = ref(null)
const canvas = ref(null)
const grown = ref(0)
const picked = ref(null)

const total = computed(() => {
  const { minutes } = props.review
  const hours = Math.floor(minutes / 60)
  return hours
    ? { value: hours, unit: t('portal.wrapped.scenes.time.hoursWord', hours) }
    : { value: minutes, unit: t('portal.wrapped.scenes.time.minutesWord', minutes) }
})
const longest = computed(() => Math.max(...props.review.days, 1))
const longDay = computed(() => {
  const watched = props.review.days.filter(Boolean).sort((a, b) => a - b)
  return watched[Math.floor(watched.length * LONG_DAY)] ?? 1
})
const busiest = computed(() => Math.max(0, props.review.days.indexOf(longest.value)))
const shown = computed(() => picked.value ?? busiest.value)
const told = computed(() => {
  const minutes = props.review.days[shown.value]
  const day = dayOfYear(props.review.year, shown.value)
  return minutes
    ? t('portal.wrapped.scenes.days.day', { day, time: time(minutes) })
    : t('portal.wrapped.scenes.days.nothing', { day })
})

let colors = {}
function draw() {
  const context = canvas.value?.getContext('2d')
  if (!context) return
  const { days } = props.review
  const { ink, first, last } = colors
  const eased = 1 - (1 - grown.value) ** 3
  context.clearRect(0, 0, SIZE, SIZE)
  context.lineCap = 'round'
  days.forEach((minutes, i) => {
    const along = i / days.length
    const angle = along * 2 * Math.PI - Math.PI / 2
    const share = Math.min(FURTHER, (minutes / longDay.value) ** FLATTENED)
    // They grow one after the other, January first.
    const out = Math.max(0, Math.min(1, eased * 1.6 - along * 0.6))
    const isPicked = i === picked.value
    const end = RADIUS + STUB + share * REACH * out + (isPicked ? 22 : 0)
    context.strokeStyle = isPicked
      ? ink
      : `hsl(${first + along * (last - first)} 95% 72% / ${Math.min(1, 0.4 + share * 0.6)})`
    context.lineWidth = isPicked ? 9 : 4.6
    context.beginPath()
    context.moveTo(SIZE / 2 + Math.cos(angle) * RADIUS, SIZE / 2 + Math.sin(angle) * RADIUS)
    context.lineTo(SIZE / 2 + Math.cos(angle) * end, SIZE / 2 + Math.sin(angle) * end)
    context.stroke()
  })
}

/** The day under the finger, or under the mouse: no button to hold. */
function point(event) {
  const box = dial.value.getBoundingClientRect()
  const x = event.clientX - box.left - box.width / 2
  const y = event.clientY - box.top - box.height / 2
  const turn = Math.atan2(y, x) / (2 * Math.PI) + 0.25
  picked.value = Math.floor((turn - Math.floor(turn)) * props.review.days.length)
}
function onKeydown(event) {
  const by = KEY_MOVES[event.key]
  if (!by) return
  event.preventDefault()
  event.stopPropagation()
  const { length } = props.review.days
  picked.value = picked.value === null ? busiest.value : (picked.value + by + length) % length
}

useFrames(
  (_, steps) => {
    grown.value = Math.min(1, grown.value + GROWTH * steps)
    draw()
  },
  computed(() => !calm.value && grown.value < 1),
)
function drawWhole() {
  if (calm.value) grown.value = 1
  draw()
}
onMounted(() => {
  colors = {
    ink: yearToken('ink')[0],
    first: Number(yearToken('day-first-hue')[0]),
    last: Number(yearToken('day-last-hue')[0]),
  }
  drawWhole()
})
watch([calm, picked], drawWhole)
</script>

<style scoped>
.sd {
  container-type: inline-size;
  position: relative;
  width: min(66dvh, 100%, 560px);
  margin: var(--portal-space-2) auto 0;
  cursor: crosshair;
  border-radius: var(--portal-radius-circle);

  --i: 2;
}
.sd canvas {
  display: block;
  width: 100%;
  aspect-ratio: var(--portal-aspect-square);
}
.sd-middle {
  position: absolute;
  inset: 0;
  display: grid;
  place-content: center;
  justify-items: center;
  pointer-events: none;
}
/* Whatever the screen, within the ring the days start from. */
.sd-total {
  font-size: min(clamp(54px, 13vw, 108px), 21cqw);
}
.sd-total--long {
  font-size: 16cqw;
}
.sd-day {
  /* As wide as the hole of the dial, whatever the day says. */
  max-width: 11rem;
  min-height: 2lh;
  color: var(--portal-year-ink-soft);
}
</style>
