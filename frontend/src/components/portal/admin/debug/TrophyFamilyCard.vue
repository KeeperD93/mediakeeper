<template>
  <article class="tfc">
    <header class="tfc-head">
      <RuTrophyIcon :icon="first.icon" />
      <div class="tfc-text">
        <h3 class="tfc-name">
          {{ $t(first.name_key) }}
          <span v-if="first.secret" class="tfc-secret">
            <EyeOff :size="12" aria-hidden="true" />
            {{ $t('portal.admin.debug.secretLabel') }}
          </span>
        </h3>
        <p class="tfc-desc">
          {{ hidden ? $t('portal.admin.debug.secretHidden') : $t(first.description_key) }}
        </p>
      </div>
      <span class="tfc-category">{{ category }}</span>
    </header>
    <ul class="tfc-tiers">
      <TrophyTierRow
        v-for="trophy in tiers"
        :key="trophy.id"
        :trophy="trophy"
        :standing="standings?.get(trophy.id)"
        :hidden="hidden"
        @reveal="id => $emit('reveal', id)"
      />
    </ul>
  </article>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { EyeOff } from 'lucide-vue-next'
import TrophyTierRow from '@/components/portal/admin/debug/TrophyTierRow.vue'
import RuTrophyIcon from '@/components/portal/admin/users/RuTrophyIcon.vue'
import { isHidden } from '@/composables/portal/useTrophyCatalogue'

const props = defineProps({
  /** The tiers found of one trophy: they share its name, its icon and its description. */
  tiers: { type: Array, required: true },
  /** By trophy id, null without a member. */
  standings: { type: Map, default: null },
  revealed: { type: Set, required: true },
})
defineEmits(['reveal'])

const { t } = useI18n()
const first = computed(() => props.tiers[0])
// A secret trophy has a single tier.
const hidden = computed(() => isHidden(first.value, props.revealed))
const category = computed(() =>
  [first.value.category, first.value.secondary_category]
    .filter(Boolean)
    .map(id => t(`portal.profile.trophyCategories.${id}`))
    .join(' · '),
)
</script>

<style scoped>
.tfc {
  min-width: 0;
  padding: var(--space-3) var(--space-3) var(--space-1);
  background: var(--bg-secondary);
  border: var(--border-width-thin) solid var(--border);
  border-radius: var(--radius-card);
}
.tfc-head {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--space-1) var(--space-3);
  align-items: center;
  padding-bottom: var(--space-2);
}
.tfc-text {
  min-width: 0;
}
.tfc-name {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-2);
  align-items: center;
  margin: 0;
  font-size: var(--text-base);
  font-weight: var(--font-bold);
  color: var(--text-primary);
}
.tfc-secret {
  display: inline-flex;
  gap: var(--space-1);
  align-items: center;
  font-size: var(--text-2xs);
  color: var(--color-warning);
}
.tfc-desc {
  max-width: 70ch;
  margin: var(--space-half) 0 0;
  font-size: var(--text-xs);
  line-height: var(--lh-normal);
  color: var(--text-muted);
}
.tfc-category {
  grid-column: 2;
  font-size: var(--text-2xs);
  color: var(--text-muted);
}
.tfc-tiers {
  margin: 0;
  padding: 0;
  list-style: none;
  border-top: var(--border-width-thin) solid var(--border);
}
@media (min-width: 768px) {
  .tfc-head {
    grid-template-columns: auto minmax(0, 1fr) auto;
  }
  .tfc-category {
    grid-column: auto;
    align-self: start;
  }
}
</style>
