<template>
  <section class="ys" :aria-labelledby="id">
    <h2 :id="id">{{ heading }}</h2>
    <slot />
  </section>
</template>

<script setup>
import { useId } from 'vue'

defineProps({ heading: { type: String, required: true } })

const id = useId()
</script>

<style scoped>
.ys {
  min-width: 0;
}
.ys h2 {
  margin: 0 0 var(--portal-space-3);
  font-size: var(--portal-text-md);
  font-weight: var(--portal-font-bold);
  color: var(--portal-text-primary);
}
</style>
