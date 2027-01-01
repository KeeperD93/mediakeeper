<template>
  <SceneFrame :title="title" :growing="false">
    <template #behind>
      <div v-if="columns.length" class="so-wall" aria-hidden="true">
        <div v-for="(column, c) in columns" :key="c">
          <YearPoster v-for="(line, i) in column" :key="i" :line="line" :index="c + i" />
        </div>
      </div>
    </template>
    <template #title>
      <span class="so-year yst-number yst-rise" :data-year="review.year">{{ review.year }}</span>
    </template>
    <p class="so-hello yst-rise">
      {{
        $t(`portal.wrapped.scenes.opening.${review.in_progress ? 'helloSoFar' : 'hello'}`, { name })
      }}
    </p>
    <p class="yst-text yst-rise so-line">
      {{
        $t('portal.wrapped.scenes.opening.story', { plays: counted('plays', review.plays), months })
      }}
    </p>
  </SceneFrame>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import YearPoster from '@/components/portal/wrapped/scenes/YearPoster.vue'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useYearWords } from '@/composables/portal/useYearWords'
import { titlesOf } from '@/utils/portal/yearInReview'

// Under that, the same few posters come back everywhere.
const ENOUGH = 4
// The wall leans: it is larger than the page, on each side.
const WIDER = 1.24
const TALLER = 1.44

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})

const { profile } = usePortalAuth()
const { counted } = useYearWords()
const name = computed(() => profile.value?.display_name || '')
const months = computed(() =>
  counted('months', props.review.months.filter(month => month.title).length),
)

const page = ref({ width: 0, height: 0 })
const measure = () => (page.value = { width: window.innerWidth, height: window.innerHeight })
const columns = computed(() => {
  const lines = titlesOf(props.review)
  if (lines.length < ENOUGH) return []
  // As in the sheet below.
  const width = Math.max(110, Math.min(176, page.value.width * 0.14)) + 16
  const tall = Math.max(5, Math.ceil((page.value.height * TALLER) / (width * 1.5)))
  const across = Math.max(5, Math.ceil((page.value.width * WIDER) / width) + 1)
  return Array.from({ length: across }, (_, c) =>
    // Twice the same half: the column slides by one and nobody sees it start again.
    Array.from({ length: tall * 2 }, (_, i) => lines[(c * 3 + (i % tall)) % lines.length]),
  )
})

onMounted(() => {
  measure()
  window.addEventListener('resize', measure, { passive: true })
})
onBeforeUnmount(() => window.removeEventListener('resize', measure))
</script>

<style scoped>
.so-wall {
  position: absolute;
  inset: -22% -12%;
  display: flex;
  gap: var(--portal-space-4);
  /* As tall as its posters: held to the height of the wall, a column would squeeze them one
     over the other. */
  align-items: flex-start;
  justify-content: center;
  opacity: 0.55;
  transform: rotate(-9deg);
  mask: radial-gradient(closest-side, rgb(0, 0, 0, 0.15), #000);
}
.so-wall > div {
  display: grid;
  flex: none;
  gap: var(--portal-space-4);
  align-content: start;
  width: clamp(110px, 14vw, 176px);
  padding-bottom: var(--portal-space-4);
  animation: so-drift 46s linear infinite;
}
.so-wall > div:nth-child(even) {
  animation-direction: reverse;
}
@keyframes so-drift {
  to {
    transform: translateY(-50%);
  }
}
.so-year {
  --so-size: min(33vw, 48dvh);

  display: block;
  width: max-content;
  /* The gradient stops at the box, and the tight letters end it before the last figure does:
     what they take is given back, with as much air on both sides. */
  padding-inline: 0.04em 0.08em;
  margin: 0 auto;
  font-size: var(--so-size);
  position: relative;
  color: transparent;
  background: var(--portal-year-ink-shine);
  background-clip: text;
}
/* The same figures under another light, that comes and goes. */
.so-year::after {
  position: absolute;
  inset: 0;
  padding: inherit;
  content: attr(data-year);
  background: var(--portal-year-ink-shine-2);
  background-clip: text;
  animation: so-shine 2.5s ease-in-out infinite alternate;
}
@keyframes so-shine {
  from {
    opacity: 0;
  }
}
/* Whatever poster goes by under them. */
.so-hello,
.so-line {
  text-shadow:
    0 0 18px var(--portal-year-base),
    0 1px 3px var(--portal-year-base);
}
.so-hello {
  margin: var(--portal-space-1-5) 0 0;
  font-size: clamp(20px, 2.2vw, 72px);
  font-weight: var(--portal-font-bold);
  overflow-wrap: anywhere;

  --i: 2;
}
.so-line {
  font-size: clamp(16px, 1.15vw, 40px);

  --i: 3;
}
@media (min-width: 640px) {
  .so-year {
    --so-size: min(29vw, 48dvh);
  }
}
@media (max-height: 620px) {
  .so-year {
    --so-size: min(33vw, 34dvh);
  }
}
</style>
