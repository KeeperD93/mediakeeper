<template>
  <div class="fm mk-page-root">
    <FmPlaces />
    <FmPath />
    <FmNames />
    <FmBar ref="bar" />
    <FmList ref="list" />
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { createFileManager } from '@/composables/file-manager/useFileManager'
import { isKeyboardTrapped } from '@/composables/useFocusTrap'
import FmBar from '@/components/file-manager/FmBar.vue'
import FmList from '@/components/file-manager/FmList.vue'
import FmNames from '@/components/file-manager/FmNames.vue'
import FmPath from '@/components/file-manager/FmPath.vue'
import FmPlaces from '@/components/file-manager/FmPlaces.vue'

const { loadPlaces, loadNaming, around, openSibling, climb, reload } = createFileManager()
const bar = ref(null)
const list = ref(null)

/** The keys of the whole page. Those of the list are its own. */
function onKeydown(event) {
  if (isKeyboardTrapped() || event.target.closest('input, textarea, select')) return
  const is = (key, { alt = false, ctrl = false } = {}) =>
    event.key === key && event.altKey === alt && (event.ctrlKey || event.metaKey) === ctrl
  const act =
    (is('ArrowLeft', { alt: true }) && (() => openSibling(around.value?.previous))) ||
    (is('ArrowRight', { alt: true }) && (() => openSibling(around.value?.next))) ||
    (is('ArrowUp', { alt: true }) && climb) ||
    (is('Backspace') && climb) ||
    (is('F5') && reload) ||
    (is('f', { ctrl: true }) && (() => bar.value.focusFilter())) ||
    (is('ArrowDown') && !list.value.holdsFocus() && (() => list.value.focusLine(0)))
  if (!act) return
  // Alt and an arrow are also those of the browser, for its own pages.
  event.preventDefault()
  act()
}

onMounted(() => {
  document.addEventListener('keydown', onKeydown)
  loadNaming()
  loadPlaces()
})
onUnmounted(() => document.removeEventListener('keydown', onKeydown))
</script>

<style scoped>
.fm {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  height: 100%;
  min-height: 0;
  padding: var(--space-4) var(--space-6);
  font-size: var(--text-sm);
  color: var(--text-secondary);
}
</style>
