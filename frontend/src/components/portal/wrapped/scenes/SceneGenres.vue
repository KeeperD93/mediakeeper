<template>
  <SceneFrame :title="title">
    <ul ref="pool" class="sg yst-rise">
      <li v-for="(genre, i) in genres" :key="genre.id" :style="layOf(genre, places[i])">
        <button
          type="button"
          class="sg-bubble"
          @pointerdown="touch(i, $event)"
          @click="picked = genre"
        >
          <span>{{ genreName(genre.id) }}</span>
          <span>{{ $t('portal.wrapped.scenes.percent', { n: genre.percentage }) }}</span>
        </button>
      </li>
    </ul>
    <p class="yst-text" role="status">
      {{ picked ? told(picked) : $t('portal.wrapped.scenes.genres.hint') }}
    </p>
  </SceneFrame>
</template>

<script setup>
import { computed, inject, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import { YEAR_STAGE } from '@/components/portal/wrapped/scenes/yearStageKey'
import { useBubbles } from '@/composables/portal/useBubbles'
import { GENRE_COLOR, useGenreData } from '@/composables/portal/useGenreData'
import { useYearWords } from '@/composables/portal/useYearWords'

const SHOWN = 6

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})

const { t } = useI18n()
const { counted } = useYearWords()
const { genreName } = useGenreData(ref([]), ref([]))
const { calm } = inject(YEAR_STAGE)

const genres = computed(() => props.review.genres.slice(0, SHOWN))
const pool = ref(null)
const { places, toss } = useBubbles(
  pool,
  computed(() => genres.value.map(genre => genre.percentage)),
  calm,
)
const picked = ref(null)
const told = genre =>
  t('portal.wrapped.scenes.genres.genre', {
    genre: genreName(genre.id),
    share: genre.percentage,
    titles: counted('titles', genre.count),
  })

const layOf = (genre, place) => ({
  '--sg-color': GENRE_COLOR[genre.id],
  '--sg-size': `${2 * (place?.r ?? 0)}px`,
  transform: place && `translate3d(${place.x - place.r}px, ${place.y - place.r}px, 0)`,
})

/** The pool may be drawn larger than it is laid out. */
function touch(index, { clientX }) {
  const box = pool.value.getBoundingClientRect()
  picked.value = genres.value[index]
  toss(index, ((clientX - box.left) * pool.value.offsetWidth) / box.width)
}
</script>

<style scoped>
.sg {
  position: relative;
  height: min(56dvh, 430px);
  padding: 0;
  margin: var(--portal-space-3) 0 0;
  list-style: none;

  --i: 1;
}
.sg li {
  position: absolute;
  top: 0;
  left: 0;
  width: var(--sg-size);
  height: var(--sg-size);
  will-change: transform;
}
.sg-bubble {
  display: grid;
  place-content: center;
  width: 100%;
  height: 100%;
  padding: 0;
  font-size: max(11px, calc(var(--sg-size) * 0.12));
  font-weight: var(--portal-font-black);
  line-height: var(--portal-lh-display);
  color: var(--portal-year-ink-dark);
  cursor: pointer;
  /* Whatever the colour of a genre, light enough for its dark name. */
  background: radial-gradient(
    circle at 32% 26%,
    color-mix(in oklab, var(--sg-color), var(--portal-year-ink) 80%),
    color-mix(in oklab, var(--sg-color), var(--portal-year-ink) 38%) 46%
  );
  border: 0;
  border-radius: var(--portal-radius-circle);
}
</style>
