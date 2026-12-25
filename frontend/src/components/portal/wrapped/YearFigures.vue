<template>
  <dl class="yf">
    <div class="yf-tile yf-tile--time">
      <dt>{{ $t('portal.profile.totalTime') }}</dt>
      <dd>
        <CountUp :value="review.minutes" :formatter="n => formatTime(Math.round(n), t)" />
      </dd>
    </div>
    <div v-for="tile in tiles" :key="tile.key" class="yf-tile">
      <dt>
        <component :is="tile.icon" :size="18" class="yf-icon" aria-hidden="true" />
        <span>
          {{ tile.label }}
          <span v-if="tile.note" class="yf-note">{{ tile.note }}</span>
        </span>
      </dt>
      <dd :class="{ 'yf-word': tile.text }">
        <CountUp v-if="tile.count" :value="tile.count" />
        <template v-else>{{ tile.text }}</template>
      </dd>
    </div>
  </dl>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { CalendarDays, Film, TrendingUp, Trophy, Tv } from 'lucide-vue-next'
import CountUp from '@/components/portal/CountUp.vue'
import { formatTime } from '@/composables/portal/useProfileXp'
import { localizedDate } from '@/utils/datetime'
import { capitalize } from '@/utils/formatIntlLabel'
import { localizedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  // A year, as the server tells it.
  review: { type: Object, required: true },
})

const { t } = useI18n()
const scope = 'portal.wrapped'

function counted(key, icon, count, note) {
  return { key, icon, count, label: t(`${scope}.${key}`, count), note }
}

const busiest = computed(() => {
  const { month, count } = props.review.busiest_month
  if (!month) return []
  const [year, number] = month.split('-').map(Number)
  return [
    {
      key: 'month',
      icon: CalendarDays,
      text: capitalize(localizedDate(new Date(year, number - 1, 1), { month: 'long' })),
      label: t(`${scope}.busiestMonth`),
      note: t(`${scope}.plays`, { n: localizedNumber(count) }, count),
    },
  ]
})

// What there was none of is left out, and so are the levels nothing dates.
const tiles = computed(() => {
  const { movies, episodes, trophies, levels } = props.review
  return [
    counted('movies', Film, movies),
    counted('episodes', Tv, episodes),
    ...busiest.value,
    counted('trophies', Trophy, trophies.count),
    counted(
      'levels',
      TrendingUp,
      levels?.gained ?? 0,
      levels && t(`${scope}.levelReached`, { level: levels.reached }),
    ),
  ].filter(tile => tile.count || tile.text)
})
</script>

<style scoped>
.yf {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 9rem), 1fr));
  gap: var(--portal-space-3);
  margin: 0;
}
.yf-tile {
  display: flex;
  flex-direction: column-reverse;
  justify-content: flex-end;
  gap: var(--portal-space-1);
  min-width: 0;
  padding: var(--portal-space-4);
  background: var(--portal-gradient-glass);
  border: var(--portal-border-width) solid var(--portal-border-default);
  border-radius: var(--portal-radius-lg);
}
.yf-tile--time {
  grid-column: 1 / -1;
  align-items: center;
  padding-block: var(--portal-space-6);
  background: var(--portal-row-me-bg);
  text-align: center;
}
.yf-tile dt {
  display: flex;
  gap: var(--portal-space-2);
  font-size: var(--portal-text-sm);
  color: var(--portal-text-body-muted);
}
.yf-tile dd {
  margin: 0;
  font-family: var(--portal-font-display);
  font-size: var(--portal-text-2xl);
  font-weight: var(--portal-font-black);
  font-variant-numeric: tabular-nums;
  color: var(--portal-text-primary);
}
.yf-tile--time dd {
  font-size: var(--portal-text-3xl);
}
/* The longest month holds in the narrowest tile. */
.yf-tile .yf-word {
  font-size: var(--portal-text-lg);
}
.yf-icon {
  flex-shrink: 0;
  color: var(--portal-accent-light);
}
.yf-note {
  display: block;
  color: var(--portal-text-secondary);
}
</style>
