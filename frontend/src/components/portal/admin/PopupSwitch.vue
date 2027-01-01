<template>
  <!-- A setting of a form window (admin-popup.css). The row is the label of the switch:
       its words flip it too. -->
  <label class="pt-check-row pt-switch-row">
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
.pt-switch-row {
  justify-content: space-between;
}
</style>
