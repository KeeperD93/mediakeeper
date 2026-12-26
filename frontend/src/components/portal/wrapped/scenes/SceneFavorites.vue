<template>
  <SceneFrame :title="title">
    <div
      v-if="kinds.length > 1"
      class="sf-tabs yst-glass yst-rise"
      :class="{ 'sf-tabs--second': kind === kinds[1] }"
      :style="{ '--i': 1 }"
    >
      <button
        v-for="one in kinds"
        :key="one"
        type="button"
        :aria-pressed="one === kind"
        @click="kind = one"
      >
        {{ $t(`portal.wrapped.scenes.favorites.${one}`) }}
      </button>
    </div>
    <ol :key="kind" class="sf-podium">
      <li
        v-for="(line, i) in review[kind].slice(0, PLACES)"
        :key="i"
        class="yst-rise"
        :class="`sf-place sf-place--${i + 1}`"
        :style="{ '--i': i + 2 }"
      >
        <button
          type="button"
          class="sf-card"
          :aria-pressed="turned.has(line)"
          @click="turn(line)"
          @pointermove="lean"
          @pointerleave="straighten"
        >
          <span class="sr-only">{{ [i + 1, line.title, ...backOf(line)].join(', ') }}</span>
          <YearPoster
            :line="line"
            :caption="line.title"
            :index="i + (kind === 'top_series' ? 3 : 0)"
            :named="false"
            large
            aria-hidden="true"
          />
          <span class="sf-back" aria-hidden="true">
            <strong>{{ backOf(line)[0] }}</strong>
            <span>{{ backOf(line)[1] }}</span>
          </span>
        </button>
        <span class="sf-rank yst-number" aria-hidden="true">{{ i + 1 }}</span>
      </li>
    </ol>
  </SceneFrame>
</template>

<script setup>
import { computed, inject, reactive, ref } from 'vue'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import YearPoster from '@/components/portal/wrapped/scenes/YearPoster.vue'
import { YEAR_STAGE } from '@/components/portal/wrapped/scenes/yearStageKey'
import { useYearWords } from '@/composables/portal/useYearWords'
import { isTv } from '@/constants/media'

const PLACES = 3

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})

const { time, counted } = useYearWords()
const { calm } = inject(YEAR_STAGE)
const kinds = computed(() => ['top_movies', 'top_series'].filter(kind => props.review[kind].length))
const kind = ref(kinds.value[0])

/** What a card says on its other side. */
function backOf(line) {
  const seen = line.seen && counted(isTv(line) ? 'episodes' : 'times', line.seen)
  return [time(line.minutes), seen].filter(Boolean)
}
const turned = reactive(new Set())
const turn = line => (turned.has(line) ? turned.delete(line) : turned.add(line))

/** The card leans towards the pointer. */
function lean({ currentTarget: card, clientX, clientY, pointerType }) {
  if (calm.value || pointerType === 'touch') return
  const box = card.parentElement.getBoundingClientRect()
  card.style.setProperty('--lean-y', `${((clientX - box.left) / box.width - 0.5) * 24}deg`)
  card.style.setProperty('--lean-x', `${(0.5 - (clientY - box.top) / box.height) * 18}deg`)
}
function straighten({ currentTarget: card }) {
  card.style.removeProperty('--lean-x')
  card.style.removeProperty('--lean-y')
}
</script>

<style scoped>
.sf-tabs {
  position: relative;
  display: inline-grid;
  grid-template-columns: 1fr 1fr;
  padding: var(--portal-space-1);
  margin-top: var(--portal-space-3);
  border-radius: var(--portal-radius-pill);
}
.sf-tabs::before {
  position: absolute;
  inset: var(--portal-space-1) 50% var(--portal-space-1) var(--portal-space-1);
  content: '';
  background: var(--portal-year-ink);
  border-radius: var(--portal-radius-pill);
  transition: transform var(--portal-dur-slower) var(--portal-ease-emphasis);
}
.sf-tabs--second::before {
  transform: translateX(100%);
}
.sf-tabs button {
  position: relative;
  min-height: var(--portal-touch-target);
  padding: 0 var(--portal-space-6);
  font-size: var(--portal-text-md);
  font-weight: var(--portal-font-extrabold);
  color: var(--portal-year-ink);
  cursor: pointer;
  background: none;
  border: 0;
  border-radius: var(--portal-radius-pill);
}
.sf-tabs button[aria-pressed='true'] {
  color: var(--portal-year-ink-dark);
}
.sf-podium {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr) minmax(0, 1fr);
  gap: clamp(10px, 3vw, 30px);
  align-items: end;
  width: min(100%, 72dvh);
  padding: 0;
  margin: var(--portal-space-4) auto 0;
  list-style: none;
  perspective: 1100px;
}
.sf-place {
  display: grid;
  justify-items: center;
  min-width: 0;
  transform-style: preserve-3d;
}
/* The first one stands in the middle, and is still read first. */
.sf-place--1 {
  grid-area: 1 / 2;
}
.sf-place--2 {
  grid-area: 1 / 1;
}
.sf-place--3 {
  grid-area: 1 / 3;
}
.sf-card {
  position: relative;
  display: block;
  width: 100%;
  padding: 0;
  color: inherit;
  cursor: pointer;
  background: none;
  border: 0;
  border-radius: var(--portal-radius-lg);
  transition: transform 0.8s var(--portal-ease-emphasis);
  transform: rotateY(var(--lean-y, 0deg)) rotateX(var(--lean-x, 0deg));
  transform-style: preserve-3d;
}
.sf-card[aria-pressed='true'] {
  transform: rotateY(180deg);
}
.sf-card > * {
  backface-visibility: hidden;
}
/* Out of sight until the card is turned, whether or not the browser knows which side it looks at. */
.sf-card[aria-pressed='false'] .sf-back {
  visibility: hidden;
  transition: visibility 0s 0.4s;
}
.sf-back {
  position: absolute;
  inset: 0;
  display: grid;
  gap: var(--portal-space-1);
  place-content: center;
  padding: var(--portal-space-2);
  font-size: var(--portal-text-base);
  color: var(--portal-year-ink-dark);
  text-align: center;
  background: var(--portal-year-ink);
  border-radius: var(--portal-radius-lg);
  transform: rotateY(180deg);
}
.sf-back strong {
  font-size: var(--portal-text-lg);
}
.sf-rank {
  margin-top: var(--portal-space-2);
  font-size: clamp(24px, 5vw, 40px);
}
@media (max-height: 620px) {
  .sf-podium {
    width: min(100%, 80dvh);
    margin-top: var(--portal-space-2);
  }
}
</style>
