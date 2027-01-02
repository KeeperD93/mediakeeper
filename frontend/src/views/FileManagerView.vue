<template>
  <div class="fm mk-page-root" @dragover="over = null">
    <FmPlaces @show-history="isHistoryOpen = true" @show-around="isShownAround = true" />
    <div class="fm-panes">
      <FmPane :label="$t('fileManager.duo.first')" @move="openWhere" />
      <FmOther v-if="isDuo" @move="openWhere" />
    </div>
    <FmActions
      data-tour="actions"
      @move="openWhere"
      @put-away="toPut = [...toPutAway]"
      @name-folders="toName = [...$event]"
    />
    <FmFolderNames v-if="toName" :folders="toName" @close="toName = null" />
    <FmPutAway v-if="toPut" :lines="toPut" @close="toPut = null" @choose-folder="sendElsewhere" />
    <FmWhere v-if="sending" @close="sending = null" @choose="send" />
    <FmCompare v-if="toCompare" />
    <FmFailures v-if="failures && !toCompare" />
    <FmHistory v-if="isHistoryOpen" @close="isHistoryOpen = false" />
    <FmTour v-if="isShownAround" @close="endTour" />
    <div ref="badge" class="fm-badge" aria-hidden="true" />
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { createFileManager } from '@/composables/file-manager/useFileManager'
import { useFileManagerVersion } from '@/composables/file-manager/useFileManagerVersion'
import { isKeyboardTrapped } from '@/composables/useFocusTrap'
import FmActions from '@/components/file-manager/FmActions.vue'
import FmCompare from '@/components/file-manager/FmCompare.vue'
import FmFailures from '@/components/file-manager/FmFailures.vue'
import FmFolderNames from '@/components/file-manager/FmFolderNames.vue'
import FmHistory from '@/components/file-manager/FmHistory.vue'
import FmOther from '@/components/file-manager/FmOther.vue'
import FmPane from '@/components/file-manager/FmPane.vue'
import FmPlaces from '@/components/file-manager/FmPlaces.vue'
import FmPutAway from '@/components/file-manager/FmPutAway.vue'
import FmTour from '@/components/file-manager/FmTour.vue'
import FmWhere from '@/components/file-manager/FmWhere.vue'

const manager = createFileManager()
const { isDuo, toPutAway, moveTo } = manager
const { gesture, toCompare, failures, undoGesture, over, badge } = manager
const isHistoryOpen = ref(false)

// The first time, the page shows itself around: once it has something to show, and no window is open.
const { wasShownAround, keepShownAround } = useFileManagerVersion()
const isShownAround = ref(false)
watch(
  () => wasShownAround.value === false && manager.places.value.length > 0 && !isKeyboardTrapped(),
  isTime => isTime && (isShownAround.value = true),
  { immediate: true },
)
function endTour() {
  isShownAround.value = false
  keepShownAround()
}

// The files to send to a folder that is being chosen, and whether they take their new names there.
const sending = ref(null)
const openWhere = (some, withNames = false) => (sending.value = { some: [...some], withNames })
function send(folder) {
  const { some, withNames } = sending.value
  sending.value = null
  moveTo(folder, some, { withNames })
}
// The folders to give other names to.
const toName = ref(null)
// The files to put away where they belong, until another folder is asked for.
const toPut = ref(null)
function sendElsewhere() {
  const some = toPut.value
  toPut.value = null
  openWhere(some, true)
}

/** The last gesture is taken back from anywhere on the page. The other keys are those of a folder. */
function onKeydown(event) {
  const isUndo = event.key.toLowerCase() === 'z' && (event.ctrlKey || event.metaKey)
  if (!isUndo || event.altKey || event.shiftKey || !gesture.value?.undoable) return
  if (isKeyboardTrapped() || event.target.closest('input, textarea, select')) return
  event.preventDefault()
  undoGesture(gesture.value)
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
  --fm-gutter: var(--space-6);

  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  height: 100%;
  min-height: 0;
  padding: var(--space-4) var(--space-6);
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.fm-panes {
  display: flex;
  flex: 1;
  gap: var(--space-4);
  min-height: 0;
}

/* Drawn by the browser under the mouse: it must be on the page, but never in sight. */
.fm-badge {
  position: fixed;
  top: -100px;
  left: 0;
  padding: var(--space-1) var(--space-3);
  color: var(--color-on-accent);
  background: var(--accent-700);
  border-radius: var(--radius-pill);
}
</style>
