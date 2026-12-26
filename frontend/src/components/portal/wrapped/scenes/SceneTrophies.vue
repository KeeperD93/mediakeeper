<template>
  <SceneFrame :title="title">
    <template #title>
      <span class="sr-only">{{ title }}</span>
      <span class="yst-line" aria-hidden="true">
        <span>
          <CountUp
            class="st-count yst-number"
            :value="review.trophies.count"
            :duration="calm ? 0 : 1500"
          />
          {{ $t('portal.wrapped.scenes.trophies.word', review.trophies.count) }}
        </span>
      </span>
    </template>
    <p v-if="line" class="yst-text yst-rise">{{ line }}</p>
    <ul class="st" :style="{ '--st-count': review.trophies.hardest.length }">
      <li
        v-for="(trophy, i) in review.trophies.hardest"
        :key="trophy.id"
        class="yst-rise"
        :style="{ '--i': i + 2 }"
      >
        <button
          type="button"
          class="st-trophy yst-glass"
          :class="`st-trophy--${trophy.rarity}`"
          @click="burst(50, $event.clientX, $event.clientY)"
        >
          <component :is="ICON_MAP[trophy.icon] || Trophy" :size="48" aria-hidden="true" />
          <span>{{ $t(trophy.name_key) }}</span>
          <span class="st-rarity">{{ $t(`portal.profile.rarity.${trophy.rarity}`) }}</span>
        </button>
      </li>
    </ul>
  </SceneFrame>
</template>

<script setup>
import { computed, inject, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import CountUp from '@/components/portal/CountUp.vue'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import { YEAR_STAGE } from '@/components/portal/wrapped/scenes/yearStageKey'
import { useYearWords } from '@/composables/portal/useYearWords'
import { ICON_MAP, Trophy } from '@/utils/portal/iconMap'

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})

const { t } = useI18n()
const { month, counted } = useYearWords()
const { calm, burst } = inject(YEAR_STAGE)

const line = computed(() => {
  const { levels, best_rank: best } = props.review
  const place =
    best &&
    t('portal.wrapped.scenes.trophies.bestRank', {
      rank: best.rank,
      month: month(Number(best.month.split('-')[1])),
    })
  return [levels?.gained && `${counted('levels', levels.gained)}.`, place].filter(Boolean).join(' ')
})
onMounted(() => burst(90))
</script>

<style scoped>
.st-count {
  font-size: 1.6em;
}
/* From one to six of them: those of a row not full stand in its middle. */
.st {
  --st-across: 2;

  display: flex;
  flex-wrap: wrap;
  gap: var(--portal-space-3);
  justify-content: center;
  padding: 0;
  margin: var(--portal-space-5) 0 0;
  list-style: none;
}
.st li {
  display: grid;
  flex: 0 0 calc((100% - (var(--st-across) - 1) * var(--portal-space-3)) / var(--st-across));
  min-width: 0;
}
.st-trophy {
  display: grid;
  gap: var(--portal-space-1);
  justify-items: center;
  align-content: center;
  min-width: 0;
  padding: var(--portal-space-3) var(--portal-space-2);
  font-size: var(--portal-text-md);
  font-weight: var(--portal-font-extrabold);
  color: var(--portal-year-ink);
  overflow-wrap: anywhere;
  cursor: pointer;
}
.st-trophy:active {
  scale: 0.95;
}
.st-trophy svg,
.st-rarity {
  color: var(--st-color);
}
.st-trophy svg {
  filter: drop-shadow(0 0 18px var(--st-color));
}
.st-rarity {
  font-size: var(--portal-text-sm);
}
.st-trophy--common {
  --st-color: var(--portal-rarity-common-soft);
}
.st-trophy--uncommon {
  --st-color: var(--portal-rarity-uncommon-soft);
}
.st-trophy--rare {
  --st-color: var(--portal-rarity-rare-soft);
}
.st-trophy--epic {
  --st-color: var(--portal-rarity-epic-soft);
}
.st-trophy--legendary {
  --st-color: var(--portal-rarity-legendary-soft);
}
.st-trophy--mythic {
  --st-color: var(--portal-rarity-mythic-soft);
}
@media (min-width: 768px) {
  .st {
    --st-across: 4;
  }
  .st-trophy {
    padding: var(--portal-space-5) var(--portal-space-3);
  }
}
@media (min-width: 1024px) {
  .st {
    --st-across: max(4, var(--st-count));
  }
}
@media (max-height: 620px) {
  .st {
    margin-top: var(--portal-space-3);
  }
  .st-trophy {
    padding-block: var(--portal-space-2-5);
  }
}
</style>
