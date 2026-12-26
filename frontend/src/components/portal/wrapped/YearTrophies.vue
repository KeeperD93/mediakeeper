<template>
  <YearSection :heading="$t('portal.wrapped.topTrophies')">
    <ul class="yt-list">
      <li
        v-for="trophy in trophies"
        :key="trophy.id"
        class="yt-trophy"
        :class="`yt-trophy--${trophy.rarity}`"
      >
        <component :is="ICON_MAP[trophy.icon] || Trophy" :size="20" aria-hidden="true" />
        <span class="yt-text">
          <span class="yt-name">{{ $t(trophy.name_key) }}</span>
          <span class="yt-rarity">{{ $t(`portal.profile.rarity.${trophy.rarity}`) }}</span>
        </span>
      </li>
    </ul>
  </YearSection>
</template>

<script setup>
import YearSection from '@/components/portal/wrapped/YearSection.vue'
import { ICON_MAP, Trophy } from '@/utils/portal/iconMap'

defineProps({
  // The hardest ones won that year.
  trophies: { type: Array, required: true },
})
</script>

<style scoped>
.yt-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--portal-space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}
.yt-trophy {
  display: flex;
  align-items: center;
  gap: var(--portal-space-3);
  min-width: 0;
  padding: var(--portal-space-3);
  color: var(--yt-color);
  background: var(--portal-surface-2);
  border: var(--portal-border-width) solid var(--portal-border-default);
  border-radius: var(--portal-radius-md);
}
.yt-trophy svg {
  flex-shrink: 0;
}
.yt-text {
  display: flex;
  flex-direction: column;
  gap: var(--portal-space-0-5);
  min-width: 0;
}
.yt-name {
  overflow-wrap: anywhere;
  font-size: var(--portal-text-base);
  font-weight: var(--portal-font-bold);
  color: var(--portal-text-primary);
}
.yt-rarity {
  font-size: var(--portal-text-sm);
}
.yt-trophy--common {
  --yt-color: var(--portal-rarity-common-soft);
}
.yt-trophy--uncommon {
  --yt-color: var(--portal-rarity-uncommon-soft);
}
.yt-trophy--rare {
  --yt-color: var(--portal-rarity-rare-soft);
}
.yt-trophy--epic {
  --yt-color: var(--portal-rarity-epic-soft);
}
.yt-trophy--legendary {
  --yt-color: var(--portal-rarity-legendary-soft);
}
.yt-trophy--mythic {
  --yt-color: var(--portal-rarity-mythic-soft);
}
</style>
