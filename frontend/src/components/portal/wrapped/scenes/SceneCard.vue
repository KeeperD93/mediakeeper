<template>
  <SceneFrame :title="title">
    <template #title>
      <span class="sr-only">{{ title }}</span>
    </template>
    <div class="sk yst-rise" @pointermove="lean" @pointerleave="straighten">
      <div ref="card" class="sk-card">
        <p class="sk-label">{{ $t('portal.wrapped.scenes.card.label', { year: review.year }) }}</p>
        <p class="sk-kind">{{ $t(`${viewer}.name`) }}</p>
        <p class="sk-why">{{ $t(`${viewer}.why`) }}</p>
        <dl>
          <div v-for="figure in figures" :key="figure.label">
            <dt>{{ figure.label }}</dt>
            <dd>{{ figure.value }}</dd>
          </div>
        </dl>
      </div>
    </div>
    <div class="sk-actions yst-rise" :style="{ '--i': 4 }">
      <button type="button" class="sk-action" @click="$emit('replay')">
        <RotateCcw :size="18" aria-hidden="true" />
        {{ $t('portal.wrapped.scenes.replay') }}
      </button>
      <button type="button" class="sk-action" @click="$emit('summary')">
        <LayoutList :size="18" aria-hidden="true" />
        {{ $t('portal.wrapped.scenes.summary') }}
      </button>
    </div>
  </SceneFrame>
</template>

<script setup>
import { computed, inject, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { LayoutList, RotateCcw } from 'lucide-vue-next'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import { YEAR_STAGE } from '@/components/portal/wrapped/scenes/yearStageKey'
import { useGenreData } from '@/composables/portal/useGenreData'
import { formatTime } from '@/composables/portal/useProfileXp'
import { useYearWords } from '@/composables/portal/useYearWords'
import { localizedNumber } from '@/utils/localizedNumber'
import { fullestMonth } from '@/utils/portal/yearInReview'

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})
defineEmits(['replay', 'summary'])

const { t } = useI18n()
const { monthTitle } = useYearWords()
const { genreName } = useGenreData(ref([]), ref([]))
const { calm } = inject(YEAR_STAGE)

const viewer = computed(() => `portal.wrapped.viewer.${props.review.viewer}`)
// What there was none of has no line.
const figures = computed(() => {
  const { minutes, months, movies, episodes, genres, trophies } = props.review
  const fullest = fullestMonth(months)
  const line = (key, value) => value && { label: t(`portal.wrapped.scenes.card.${key}`), value }
  return [
    line('time', formatTime(minutes, t)),
    line('month', fullest.minutes && monthTitle(fullest.month)),
    line('movies', movies && localizedNumber(movies)),
    line('episodes', episodes && localizedNumber(episodes)),
    line('genre', genres.length && genreName(genres[0].id)),
    line('trophies', trophies.count && localizedNumber(trophies.count)),
  ].filter(Boolean)
})

const card = ref(null)
/** The card leans towards the pointer, and its light follows. */
function lean({ currentTarget, clientX, clientY }) {
  if (calm.value) return
  const box = currentTarget.getBoundingClientRect()
  const x = (clientX - box.left) / box.width
  const y = (clientY - box.top) / box.height
  const { style } = card.value
  style.setProperty('--lean-y', `${(x - 0.5) * 26}deg`)
  style.setProperty('--lean-x', `${(0.5 - y) * 20}deg`)
  style.setProperty('--light-x', `${(x - 0.5) * 100}%`)
  style.setProperty('--light-y', `${(y - 0.5) * 100}%`)
}
function straighten() {
  card.value.removeAttribute('style')
}
</script>

<style scoped>
.sk {
  width: min(430px, 100%);
  margin: auto;
  perspective: 900px;
}
.sk-card {
  position: relative;
  padding: var(--portal-space-5);
  overflow: hidden;
  text-align: left;
  background: var(--portal-year-card);
  border-radius: 30px;
  box-shadow: var(--portal-shadow-deep);
  transform: rotateX(var(--lean-x, 0deg)) rotateY(var(--lean-y, 0deg));
  transition: transform var(--portal-dur-med) ease-out;
}
.sk-card::before {
  position: absolute;
  inset: 0;
  content: '';
  background: var(--portal-year-card-foil);
}
.sk-card::after {
  position: absolute;
  inset: -50%;
  pointer-events: none;
  content: '';
  background: radial-gradient(circle at 40% 30%, rgb(255, 255, 255, 0.22), transparent 30%);
  transform: translate(var(--light-x, 0), var(--light-y, 0));
}
.sk-card > * {
  position: relative;
}
.sk-card p {
  margin: 0;
}
.sk-label,
.sk-why {
  font-size: var(--portal-text-base);
  color: var(--portal-year-ink-soft);
}
.sk-kind {
  font-family: var(--portal-font-display);
  font-size: clamp(28px, 8vw, 40px);
  font-weight: var(--portal-font-black);
  line-height: var(--portal-lh-display);
}
.sk-card dl {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--portal-space-3);
  margin: var(--portal-space-4) 0 0;
}
.sk-card dt {
  font-size: var(--portal-text-sm);
  color: var(--portal-year-ink-soft);
}
.sk-card dd {
  margin: 0;
  overflow-wrap: anywhere;
  font-size: var(--portal-text-xl);
  font-weight: var(--portal-font-black);
}
.sk-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--portal-space-3);
  justify-content: center;
  margin-top: var(--portal-space-5);
}
.sk-action {
  display: inline-flex;
  gap: var(--portal-space-2);
  align-items: center;
  min-height: var(--portal-touch-target);
  padding: 0 var(--portal-space-5);
  font-size: var(--portal-text-base);
  font-weight: var(--portal-font-bold);
  color: var(--portal-year-ink);
  cursor: pointer;
  background: var(--portal-year-glass-strong);
  border: 0;
  border-radius: var(--portal-radius-pill);
}
@media (hover: hover) {
  .sk-action:hover {
    background: var(--portal-year-track);
  }
}
@media (min-width: 640px) {
  .sk-card {
    padding: 26px;
  }
}
@media (max-height: 620px) {
  .sk-card {
    padding: var(--portal-space-4) var(--portal-space-5);
  }
  .sk-card dl {
    gap: var(--portal-space-1-5);
    margin-top: var(--portal-space-2-5);
  }
  .sk-actions {
    margin-top: var(--portal-space-3);
  }
}
</style>
