<template>
  <div class="pt-debug-panel">
    <section class="pt-debug-card">
      <h3 class="pt-debug-title">{{ $t('portal.admin.debug.catalogueSection') }}</h3>
      <p class="pt-debug-sub">
        {{ $t('portal.admin.debug.howToFinished', shownValues(finishedMeans)) }}
      </p>
      <TrophyFilters
        v-model:query="query"
        v-model:category="category"
        v-model:tier="tier"
        v-model:held="held"
        :categories="categories"
        :tiers="tiers"
        :of-member="Boolean(standings)"
      />
      <label class="pt-debug-field">
        {{ $t('portal.admin.debug.progressOf') }}
        <MemberSelect
          v-model="userId"
          :users="users"
          :empty-label="$t('portal.admin.debug.progressOfNobody')"
        />
      </label>
      <p class="pt-debug-sub" role="status">
        {{ $t('portal.admin.debug.trophiesFound', { n: found.length }, found.length) }}
      </p>
    </section>

    <TrophyFamilyCard
      v-for="family in families"
      :key="family[0].name_key"
      :tiers="family"
      :standings="standings"
      :revealed="revealed"
      @reveal="id => $emit('reveal', id)"
    />
  </div>
</template>

<script setup>
import MemberSelect from '@/components/portal/admin/debug/MemberSelect.vue'
import TrophyFamilyCard from '@/components/portal/admin/debug/TrophyFamilyCard.vue'
import TrophyFilters from '@/components/portal/admin/debug/TrophyFilters.vue'
import { shownValues, useTrophyCatalogue } from '@/composables/portal/useTrophyCatalogue'

const props = defineProps({
  trophies: { type: Array, required: true },
  /** What « finished » means, in the numbers of the server. */
  finishedMeans: { type: Object, required: true },
  users: { type: Array, required: true },
  /** How far the member chosen is, by trophy id; null without one. */
  standings: { type: Map, default: null },
  /** The secret trophies the administrator asked to reveal, by id. */
  revealed: { type: Set, required: true },
})
const userId = defineModel('userId', { type: Number, default: null })
defineEmits(['reveal'])

const { query, category, tier, held, categories, tiers, found, families } = useTrophyCatalogue(
  () => props.trophies,
  () => props.standings,
)
</script>

<!-- Styles live in assets/styles/portal/admin-debug.css, under the .pt-debug root of the page. -->
