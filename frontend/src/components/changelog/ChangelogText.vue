<template>
  <template v-for="({ words, code }, n) in inPieces(text)" :key="n">
    <code v-if="code" class="clg-code">{{ words }}</code>
    <template v-else>{{ words }}</template>
  </template>
</template>

<script setup>
import { inPieces } from '@/utils/changelog'

defineProps({
  text: { type: String, required: true },
})
</script>

<style scoped>
.clg-code {
  padding: 2px var(--clg-sp-1);
  overflow-wrap: anywhere;
  font-family: var(--clg-mono);
  font-size: var(--clg-fs-sm);
  color: var(--clg-text);
  background: var(--clg-fill-3);
  border-radius: var(--clg-radius-xs);
}
</style>
