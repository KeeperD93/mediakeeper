<template>
  <div class="fm mk-page-root">
    <FmPlaces @show-history="isHistoryOpen = true" />
    <FmPath />
    <FmNames />
    <FmBar ref="bar" />
    <FmList ref="list" @move="openWhere" />
    <FmActions @move="openWhere()" @put-away="toPut = [...toPutAway]" />
    <FmPutAway v-if="toPut" :lines="toPut" @close="toPut = null" @choose-folder="sendElsewhere" />
    <FmWhere v-if="sending" @close="sending = null" @choose="send" />
    <FmCompare v-if="toCompare" />
    <FmFailures v-if="failures && !toCompare" />
    <FmHistory v-if="isHistoryOpen" @close="isHistoryOpen = false" />
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { createFileManager } from '@/composables/file-manager/useFileManager'
import { isKeyboardTrapped } from '@/composables/useFocusTrap'
import FmActions from '@/components/file-manager/FmActions.vue'
import FmBar from '@/components/file-manager/FmBar.vue'
import FmCompare from '@/components/file-manager/FmCompare.vue'
import FmFailures from '@/components/file-manager/FmFailures.vue'
import FmHistory from '@/components/file-manager/FmHistory.vue'
import FmList from '@/components/file-manager/FmList.vue'
import FmNames from '@/components/file-manager/FmNames.vue'
import FmPath from '@/components/file-manager/FmPath.vue'
import FmPlaces from '@/components/file-manager/FmPlaces.vue'
import FmPutAway from '@/components/file-manager/FmPutAway.vue'
import FmWhere from '@/components/file-manager/FmWhere.vue'

const manager = createFileManager()
const { around, openSibling, climb, reload, toPutAway, tickedLines } = manager
const { gesture, toCompare, failures, moveTo, deleteThese, undoGesture } = manager
const bar = ref(null)
const list = ref(null)
const isHistoryOpen = ref(false)

// The files to send to a folder that is being chosen, and whether they take their new names there.
const sending = ref(null)
const openWhere = (some = tickedLines.value, withNames = false) => {
  if (some.length) sending.value = { some: [...some], withNames }
}
function send(folder) {
  const { some, withNames } = sending.value
  sending.value = null
  moveTo(folder, some, { withNames })
}
// The files to put away where they belong, until another folder is asked for.
const toPut = ref(null)
function sendElsewhere() {
  const some = toPut.value
  toPut.value = null
  openWhere(some, true)
}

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
    (is('Delete') && !event.repeat && (() => deleteThese())) ||
    (is('z', { ctrl: true }) && gesture.value?.undoable && (() => undoGesture(gesture.value))) ||
    (is('f', { ctrl: true }) && (() => bar.value.focusFilter())) ||
    (is('ArrowDown') && !list.value.holdsFocus() && (() => list.value.focusLine(0)))
  if (!act) return
  // Alt and an arrow are also those of the browser, for its own pages.
  event.preventDefault()
  act()
}

onMounted(() => {
  document.addEventListener('keydown', onKeydown)
  manager.loadNaming()
  manager.loadPlaces()
  manager.resume()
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
