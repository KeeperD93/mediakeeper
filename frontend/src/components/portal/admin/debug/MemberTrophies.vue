<template>
  <TrophyFilters
    v-model:query="query"
    v-model:category="category"
    v-model:tier="tier"
    v-model:held="held"
    :categories="categories"
    :tiers="tiers"
    :of-member="Boolean(standings)"
  />
  <p class="pt-debug-sub" role="status">
    {{ $t('portal.admin.debug.trophiesFound', { n: found.length }, found.length) }}
  </p>
  <!-- With every button off, the list itself is what the keyboard scrolls. -->
  <ul ref="listRef" class="pt-debug-ach-list" :tabindex="disabled ? 0 : undefined">
    <li
      v-for="trophy in found"
      :key="trophy.id"
      class="pt-debug-ach-row mtr-row"
      :data-trophy-id="trophy.id"
    >
      <div class="pt-debug-ach-meta">
        <span class="pt-debug-ach-name">{{ $t(trophy.name_key) }}</span>
        <span class="mtr-facts">
          <span class="pt-debug-ach-tag">
            {{ $t('portal.admin.debug.tier', { n: trophy.tier }) }}
          </span>
          <TrophyRarity :rarity="trophy.rarity" />
          <TrophyStanding
            v-if="standings?.has(trophy.id)"
            :standing="standings.get(trophy.id)"
            :hidden="isHidden(trophy, revealed)"
          />
        </span>
      </div>
      <div class="pt-debug-ach-actions">
        <button
          type="button"
          class="pt-debug-btn pt-debug-btn--small"
          :disabled="disabled || isHeld(trophy)"
          :aria-label="labelOf('achievementUnlock', trophy)"
          @click="act('give', trophy, isHidden(trophy, revealed))"
        >
          {{ $t('portal.admin.debug.achievementUnlock') }}
        </button>
        <button
          type="button"
          class="pt-debug-btn pt-debug-btn--small pt-debug-btn--danger"
          :disabled="disabled"
          :aria-label="labelOf(takeKey(trophy), trophy)"
          @click="act('take', trophy, isHeld(trophy))"
        >
          {{ $t(`portal.admin.debug.${takeKey(trophy)}`) }}
        </button>
      </div>
    </li>
  </ul>
</template>

<script setup>
import { nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import TrophyFilters from '@/components/portal/admin/debug/TrophyFilters.vue'
import TrophyRarity from '@/components/portal/admin/debug/TrophyRarity.vue'
import TrophyStanding from '@/components/portal/admin/debug/TrophyStanding.vue'
import { isHidden, useTrophyCatalogue } from '@/composables/portal/useTrophyCatalogue'

const props = defineProps({
  trophies: { type: Array, required: true },
  /** How far the member is, by trophy id; null while it is not known. */
  standings: { type: Map, default: null },
  /** The secret trophies the administrator asked to reveal, by id. */
  revealed: { type: Set, required: true },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['give', 'take'])

const { t } = useI18n()
const { query, category, tier, held, categories, tiers, found } = useTrophyCatalogue(
  () => props.trophies,
  () => props.standings,
)

const isHeld = trophy => Boolean(props.standings?.get(trophy.id)?.unlocked)
// Not held yet, there is still a progress to send back to its start.
const takeKey = trophy => (isHeld(trophy) ? 'achievementLock' : 'trophyRestart')
const labelOf = (key, trophy) =>
  [
    t(`portal.admin.debug.${key}`),
    t(trophy.name_key),
    t('portal.admin.debug.tier', { n: trophy.tier }),
  ].join(', ')

const listRef = ref(null)
let actedOn = null
function act(action, trophy, how) {
  actedOn = trophy.id
  emit(action, trophy, how)
}

// An action turns its own button off, and the focus goes with it: whoever uses the keyboard
// goes on from the same trophy, or from the first one if it left the list.
watch([() => props.disabled, () => props.standings], async () => {
  await nextTick()
  const focused = document.activeElement
  if (props.disabled || !actedOn || (focused !== document.body && !focused.disabled)) return
  const buttons = 'button:not([disabled])'
  const next =
    listRef.value.querySelector(`[data-trophy-id="${actedOn}"] ${buttons}`) ??
    listRef.value.querySelector(buttons)
  next?.focus()
})
</script>

<style scoped>
/* Over the row of the shared stylesheet, whatever order both are loaded in. */
.pt-debug-ach-row.mtr-row {
  flex-direction: column;
  align-items: stretch;
}
.mtr-facts {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-half) var(--space-2);
  align-items: center;
}
@media (min-width: 768px) {
  .pt-debug-ach-row.mtr-row {
    flex-direction: row;
    align-items: center;
  }
}
</style>
