<template>
  <span class="lb-name">
    <span class="lb-name-text">{{ name }}</span>
    <StaffBadge :badge="badge" />
  </span>
</template>

<script setup>
import StaffBadge from '@/components/common/StaffBadge.vue'

defineProps({
  name: { type: String, default: '' },
  badge: { type: String, default: null },
})
</script>

<style scoped>
/* Only the name is cut when too long: the staff badge stays whole beside it. */
.lb-name {
  display: flex;
  align-items: center;
  gap: var(--portal-space-1-5);
  min-width: 0;
}
.lb-name-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
