<template>
  <YearSection :heading="$t('portal.wrapped.topGenres')">
    <ul class="yg-list">
      <li v-for="genre in shown" :key="genre.id" :style="{ '--yg-color': GENRE_COLOR[genre.id] }">
        <span class="yg-name">{{ genreName(genre.id) }}</span>
        <span class="yg-share">
          {{ $t('portal.wrapped.scenes.percent', { n: genre.percentage }) }}
        </span>
        <span class="yg-track" aria-hidden="true">
          <span class="yg-fill" :style="{ width: `${genre.percentage}%` }" />
        </span>
      </li>
    </ul>
  </YearSection>
</template>

<script setup>
import { computed, ref } from 'vue'
import YearSection from '@/components/portal/wrapped/YearSection.vue'
import { GENRE_COLOR, useGenreData } from '@/composables/portal/useGenreData'

const SHOWN = 5

const props = defineProps({
  // As on the profile page, the most watched first.
  genres: { type: Array, required: true },
})

const { genreName } = useGenreData(ref([]), ref([]))
const shown = computed(() => props.genres.slice(0, SHOWN))
</script>

<style scoped>
.yg-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--portal-space-3);
  margin: 0;
  padding: var(--portal-space-4);
  list-style: none;
  background: var(--portal-surface-2);
  border: var(--portal-border-width) solid var(--portal-border-default);
  border-radius: var(--portal-radius-md);
}
.yg-list li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: var(--portal-space-1) var(--portal-space-3);
  font-size: var(--portal-text-base);
  color: var(--portal-text-primary);
}
.yg-share {
  color: var(--portal-text-body-muted);
  font-variant-numeric: tabular-nums;
}
.yg-track {
  grid-column: 1 / -1;
  height: var(--portal-wizard-progress-height);
  overflow: hidden;
  background: var(--portal-surface-4);
  border-radius: var(--portal-radius-pill);
}
.yg-fill {
  display: block;
  height: 100%;
  background: var(--yg-color);
  border-radius: inherit;
}
</style>
