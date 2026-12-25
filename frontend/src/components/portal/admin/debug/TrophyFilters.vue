<template>
  <div class="pt-debug-ach-filter">
    <input
      v-model="query"
      type="search"
      class="pt-debug-input"
      :placeholder="$t('portal.admin.debug.achievementSearch')"
      :aria-label="$t('portal.admin.debug.achievementSearch')"
    />
    <select
      v-model="category"
      class="pt-debug-select mk-select-chevron"
      :aria-label="$t('portal.admin.debug.categoryLabel')"
    >
      <option value="">{{ $t('portal.admin.debug.categoryAll') }}</option>
      <option v-for="id in categories" :key="id" :value="id">
        {{ $t(`portal.profile.trophyCategories.${id}`) }}
      </option>
    </select>
    <select
      v-model="tier"
      class="pt-debug-select mk-select-chevron"
      :aria-label="$t('portal.admin.debug.tierLabel')"
    >
      <option value="">{{ $t('portal.admin.debug.tierAll') }}</option>
      <option v-for="{ level, rarity } in tiers" :key="level" :value="level">
        {{ $t('portal.admin.debug.tier', { n: level }) }} ·
        {{ $t(`portal.profile.rarity.${rarity}`) }}
      </option>
    </select>
    <select
      v-if="ofMember"
      v-model="held"
      class="pt-debug-select mk-select-chevron"
      :aria-label="$t('portal.admin.debug.heldLabel')"
    >
      <option v-for="id in TROPHY_FILTER" :key="id" :value="id">
        {{ $t(`portal.admin.debug.held.${id}`) }}
      </option>
    </select>
  </div>
</template>

<script setup>
import { TROPHY_FILTER } from '@/constants/adminDebug'

defineProps({
  categories: { type: Array, required: true },
  tiers: { type: Array, required: true },
  /** Whether a member is chosen: what they hold can then be asked for. */
  ofMember: { type: Boolean, default: false },
})
const query = defineModel('query', { type: String, required: true })
const category = defineModel('category', { type: String, required: true })
const tier = defineModel('tier', { type: [Number, String], required: true })
const held = defineModel('held', { type: String, required: true })
</script>

<!-- Styles live in assets/styles/portal/admin-debug.css, under the .pt-debug root of the page. -->
