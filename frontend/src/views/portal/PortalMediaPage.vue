<template>
  <PortalMediaDetail :key="`${type}/${id}`" />
</template>

<script setup>
// One page per title, a film and a series of the same number being two: whatever answers
// late for the title left behind lands on a page that is gone, never on the next one.
import PortalMediaDetail from '@/views/portal/PortalMediaDetail.vue'

defineProps({
  type: { type: String, required: true },
  id: { type: String, required: true },
})
</script>
