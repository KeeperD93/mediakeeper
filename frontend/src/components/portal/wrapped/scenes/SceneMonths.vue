<template>
  <SceneFrame :title="title">
    <div
      class="sm yst-rise"
      role="slider"
      tabindex="0"
      :aria-label="$t('portal.wrapped.scenes.months.pick')"
      aria-valuemin="1"
      :aria-valuemax="months.length"
      :aria-valuenow="at + 1"
      :aria-valuetext="[heading, line].filter(Boolean).join('. ')"
      @pointerdown="grab"
      @pointermove="slide"
      @pointerup="drop"
      @pointercancel="letGo"
      @keydown="onKeydown"
    >
      <span
        v-for="(month, i) in months"
        :key="month.month"
        class="sm-card"
        :style="layOf(i - at + offset)"
      >
        <YearPoster :line="month.title" :caption="monthTitle(month.month)" :index="i" large />
      </span>
    </div>
    <p class="sm-month yst-rise" :style="{ '--i': 3 }">{{ heading }}</p>
    <p class="yst-text sm-line">{{ line }}</p>
  </SceneFrame>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import YearPoster from '@/components/portal/wrapped/scenes/YearPoster.vue'
import { useYearWords } from '@/composables/portal/useYearWords'
import { fullestMonth } from '@/utils/portal/yearInReview'

// A finger that slides that far turns one card.
const CARD_PX = 120
const TAP_PX = 8
// Half the share of the fan the card in front takes.
const MIDDLE = 0.1
const FARTHEST = 4
// How far each card stands from the one before, in hundredths of its width. The two in front change places
// side by side: closer, one would go through the other. Behind them, the fan is tight.
const FIRST_STEP = 106
const NEXT_STEP = 46
const KEY_MOVES = { ArrowRight: 1, ArrowLeft: -1 }

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})

const { t } = useI18n()
const { time, monthTitle, counted } = useYearWords()

// A year under way stops at its last month: those to come have nothing to say yet.
const months = props.review.in_progress
  ? props.review.months.slice(0, 1 + props.review.months.findLastIndex(m => m.title || m.minutes))
  : props.review.months
const at = ref(fullestMonth(months).month - 1)
const offset = ref(0)
const shown = computed(() => months[at.value])
const heading = computed(() =>
  t('portal.wrapped.scenes.months.month', {
    month: monthTitle(shown.value.month),
    time: time(shown.value.minutes),
  }),
)
const line = computed(() => {
  const { minutes, movies, episodes, title } = shown.value
  // Some time and no title: the end of a film begun the month before.
  if (!title) return minutes ? '' : t('portal.wrapped.scenes.months.nothing')
  const seen = [movies && counted('movies', movies), episodes && counted('episodes', episodes)]
  const favorite = t('portal.wrapped.scenes.months.favorite', { title: title.title })
  return [seen.filter(Boolean).join(', '), favorite].filter(Boolean).join('. ')
})

/** A fan of cards, the farther from the middle the smaller and the darker. */
function layOf(from) {
  const far = Math.abs(from)
  const aside = Math.sign(from) * (Math.min(far, 1) * FIRST_STEP + Math.max(far - 1, 0) * NEXT_STEP)
  return {
    zIndex: 20 - Math.round(far * 2),
    opacity: far > FARTHEST ? 0 : 1,
    transform: `translate3d(${aside}%, ${far * 3}%, 0) rotate(${from * 5}deg) scale(${Math.max(0.45, 1.06 - far * 0.13)})`,
    '--shade': Math.min(0.65, far * 0.2),
  }
}

let hold = null
function grab(event) {
  if (event.isPrimary) hold = { x: event.clientX, y: event.clientY, sideways: false }
}
function letGo() {
  hold = null
  offset.value = 0
}
function slide(event) {
  if (!hold) return
  const x = event.clientX - hold.x
  if (!hold.sideways) {
    const y = event.clientY - hold.y
    if (Math.max(Math.abs(x), Math.abs(y)) < TAP_PX) return
    // Upwards or downwards, the scene goes instead.
    if (Math.abs(y) >= Math.abs(x)) return letGo()
    hold.sideways = true
    event.currentTarget.setPointerCapture(event.pointerId)
  }
  offset.value = x / CARD_PX
}
function drop(event) {
  if (!hold) return
  const { x, sideways } = hold
  const gone = event.clientX - x
  letGo()
  if (sideways) return turn(-Math.round(gone / CARD_PX) || -Math.sign(gone))
  // A tap on one side brings the card of that side.
  const box = event.currentTarget.getBoundingClientRect()
  const side = (event.clientX - box.left) / box.width - 0.5
  if (Math.abs(side) > MIDDLE) turn(Math.sign(side))
}
function turn(by) {
  at.value = Math.max(0, Math.min(months.length - 1, at.value + by))
}
function onKeydown(event) {
  const by = KEY_MOVES[event.key]
  if (!by) return
  event.preventDefault()
  event.stopPropagation()
  turn(by)
}
</script>

<style scoped>
.sm {
  position: relative;
  height: min(48dvh, 380px);
  margin-top: var(--portal-space-3);
  cursor: grab;
  border-radius: var(--portal-radius-2xl);

  --i: 2;
}
.sm-card {
  --sm-width: min(29dvh, 190px);

  position: absolute;
  top: 50%;
  left: 50%;
  width: var(--sm-width);
  margin: calc(var(--sm-width) * -0.75) 0 0 calc(var(--sm-width) * -0.5);
  pointer-events: none;
  transition:
    transform var(--portal-dur-long) var(--portal-ease-emphasis),
    opacity var(--portal-dur-slower) linear;
}
.sm-card::after {
  position: absolute;
  inset: 0;
  content: '';
  background: var(--portal-year-base);
  border-radius: var(--portal-radius-lg);
  opacity: var(--shade);
  transition: opacity var(--portal-dur-slower) linear;
}
.sm-month {
  margin: var(--portal-space-2) 0 0;
  font-size: var(--portal-text-xl);
  font-weight: var(--portal-font-extrabold);
}
.sm-line {
  /* Two lines on a phone: the cards above do not jump from one month to the next. */
  min-height: 2lh;
  margin-top: var(--portal-space-1);
}
@media (min-width: 768px) {
  .sm-line {
    min-height: 1lh;
  }
}
</style>
