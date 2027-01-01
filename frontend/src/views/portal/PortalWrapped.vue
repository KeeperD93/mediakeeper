<template>
  <!-- One stage per year: another one starts again from its first scene, and none plays while the year
       asked for loads: the one before would tell its own. -->
  <YearStage
    v-if="review && !loading && !isSummary"
    :key="review.year"
    :review="review"
    @summary="$router.push(summaryOf(review.year))"
    @end="markSeen(review.year)"
  />
  <div v-else class="yr mk-page-root">
    <header class="yr-header">
      <h1>{{ $t('portal.wrapped.title') }}</h1>
      <p v-if="review" class="yr-subtitle">
        {{ $t('portal.wrapped.subtitle', { year: review.year }) }}
        <span v-if="review.in_progress" class="yr-pill">{{ $t('portal.wrapped.inProgress') }}</span>
      </p>
      <router-link v-if="review" :to="{ query: { year: review.year } }" class="yr-action yr-open">
        <Clapperboard :size="18" aria-hidden="true" />
        {{ $t('portal.wrapped.scenes.open') }}
      </router-link>
      <nav v-if="years.length > 1" :aria-label="$t('portal.wrapped.years')">
        <ul class="yr-years">
          <li v-for="year in years" :key="year">
            <router-link
              :to="summaryOf(year)"
              class="yr-year"
              :class="{ 'yr-year--on': year === review?.year }"
              :aria-current="year === review?.year ? 'page' : undefined"
            >
              {{ year }}
            </router-link>
          </li>
        </ul>
      </nav>
    </header>

    <div v-if="loading" class="yr-note"><MkSpinner size="sm" /></div>

    <div v-else-if="failed" class="yr-note" role="alert">
      <p>{{ $t('portal.wrapped.loadFailed') }}</p>
      <button type="button" class="yr-action" @click="load(asked)">{{ $t('common.retry') }}</button>
    </div>

    <template v-else-if="review">
      <p v-if="review.in_progress" class="yr-hint">{{ $t('portal.wrapped.inProgressHint') }}</p>
      <YearFigures :review="review" />
      <div class="yr-columns">
        <YearFavorites
          v-if="review.top_movies.length"
          :heading="$t('portal.wrapped.topMovies')"
          :titles="review.top_movies"
        />
        <YearFavorites
          v-if="review.top_series.length"
          :heading="$t('portal.wrapped.topSeries')"
          :titles="review.top_series"
        />
        <YearGenres v-if="review.genres.length" :genres="review.genres" />
        <YearTrophies v-if="review.trophies.hardest.length" :trophies="review.trophies.hardest" />
      </div>
    </template>

    <div v-else class="yr-note">
      <CalendarDays :size="32" aria-hidden="true" />
      <p>{{ $t(missing ? 'portal.wrapped.nothingThatYear' : 'portal.wrapped.nothingYet') }}</p>
      <router-link v-if="missing" :to="{ query: {} }" class="yr-action">
        {{ $t('portal.wrapped.otherYears') }}
      </router-link>
      <router-link v-else :to="{ name: PORTAL_TAB.ME }" class="yr-action">
        {{ $t('portal.wrapped.backToProfile') }}
      </router-link>
    </div>
  </div>
</template>

<script setup>
import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { CalendarDays, Clapperboard } from 'lucide-vue-next'
import MkSpinner from '@/components/common/MkSpinner.vue'
import YearFavorites from '@/components/portal/wrapped/YearFavorites.vue'
import YearFigures from '@/components/portal/wrapped/YearFigures.vue'
import YearGenres from '@/components/portal/wrapped/YearGenres.vue'
import YearTrophies from '@/components/portal/wrapped/YearTrophies.vue'
import YearStage from '@/components/portal/wrapped/scenes/YearStage.vue'
import { useYearInReview } from '@/composables/portal/useYearInReview'
import { PORTAL_TAB } from '@/constants/portal'
import { YEAR_VIEW } from '@/constants/yearInReview'

const route = useRoute()
const { review, years, loading, failed, missing, load, markSeen } = useYearInReview()

const isSummary = computed(() => route.query.view === YEAR_VIEW.SUMMARY)
const summaryOf = year => ({ query: { year, view: YEAR_VIEW.SUMMARY } })

// The address names the year, for the notification to lead to its own.
const asked = computed(() => route.query.year)
watch(
  asked,
  year => {
    // Leaving also takes the year off the address: nothing to work out for that.
    if (route.name === PORTAL_TAB.WRAPPED) load(year)
  },
  { immediate: true },
)
// The summary says it all at once: opening it is as good as the last scene.
watch(
  () => isSummary.value && !loading.value && review.value?.year,
  year => year && markSeen(year),
  { immediate: true },
)
</script>

<style scoped>
.yr {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
  gap: var(--portal-space-6);
  /* As wide as the ranking page, whatever a year holds. */
  width: min(100%, 880px);
  margin: 0 auto var(--portal-space-6);
  /* The layout keeps the page clear of the bars, above and below. */
  padding-inline: var(--portal-space-4);
}
.yr-header h1 {
  margin: 0;
  font-size: var(--portal-text-xl);
  font-weight: var(--portal-font-extrabold);
  color: var(--portal-text-primary);
}
.yr-subtitle {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--portal-space-2);
  margin: var(--portal-space-1) 0 0;
  font-size: var(--portal-text-base);
  color: var(--portal-text-body-muted);
}
.yr-pill {
  padding: var(--portal-space-0-5) var(--portal-space-2);
  font-size: var(--portal-text-xs);
  font-weight: var(--portal-font-bold);
  color: var(--portal-color-warning-soft);
  border: var(--portal-border-width) solid currentColor;
  border-radius: var(--portal-radius-pill);
}
.yr-years {
  display: flex;
  flex-wrap: wrap;
  gap: var(--portal-space-2);
  margin: var(--portal-space-4) 0 0;
  padding: 0;
  list-style: none;
}
.yr-year,
.yr-action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: var(--portal-touch-target);
  min-height: var(--portal-touch-target);
  padding: 0 var(--portal-space-4);
  font-size: var(--portal-text-base);
  font-weight: var(--portal-font-bold);
  color: var(--portal-text-primary);
  text-decoration: none;
  cursor: pointer;
  background: var(--portal-surface-3);
  border: var(--portal-border-width) solid var(--portal-border-default);
  border-radius: var(--portal-radius-pill);
}
.yr-open {
  gap: var(--portal-space-2);
  margin-top: var(--portal-space-3);
}
.yr-year--on {
  background: var(--portal-accent);
  box-shadow: var(--portal-shadow-pill);
}
.yr-hint {
  margin: 0;
  font-size: var(--portal-text-sm);
  color: var(--portal-text-body-muted);
}
.yr-columns {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr));
  gap: var(--portal-space-6);
}
.yr-note {
  display: grid;
  justify-items: center;
  gap: var(--portal-space-4);
  padding: var(--portal-space-12) var(--portal-space-4);
  font-size: var(--portal-text-base);
  color: var(--portal-text-body-muted);
  text-align: center;
}
.yr-note p {
  margin: 0;
}
.yr-year:focus-visible,
.yr-action:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
@media (hover: hover) {
  .yr-year:not(.yr-year--on):hover,
  .yr-action:hover {
    background: var(--portal-surface-5);
  }
}
</style>
