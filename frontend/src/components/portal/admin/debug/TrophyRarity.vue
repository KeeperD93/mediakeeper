<template>
  <span class="ru-trophy-rarity" :class="`ru-trophy-rarity--${rarity}`">
    {{ $t(`portal.profile.rarity.${rarity}`) }}
  </span>
</template>

<script setup>
// The pill the page of the users gives a trophy: one look for both.
import '@/assets/styles/portal/admin-users-feed.css'

defineProps({
  rarity: { type: String, required: true },
})
</script>
