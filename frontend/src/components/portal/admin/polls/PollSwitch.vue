<template>
  <!-- The row is the label of the switch: its words flip it too. -->
  <label class="pt-check-row aps">
    <span>{{ label }}</span>
    <MkToggle v-model="on" :aria-label="label" />
  </label>
</template>

<script setup>
import MkToggle from '@/components/common/MkToggle.vue'

const on = defineModel({ type: Boolean, required: true })
defineProps({
  label: { type: String, required: true },
})
</script>

<style scoped>
.aps {
  justify-content: space-between;
}
</style>
