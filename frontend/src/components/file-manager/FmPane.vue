<template>
  <section
    class="fm-pane"
    :class="{
      'fm-pane--duo': isDuo,
      on: isDuo && active === pane,
      'fm-pane--target': over !== null && over === listing.here,
    }"
    :aria-label="isDuo ? label : undefined"
    @focusin="active = pane"
    @pointerdown="active = pane"
    @dragover="overFolder($event, listing.here)"
    @drop="dropIn($event, listing.here)"
  >
    <slot />
    <FmPath data-tour="path" @rename="renaming = openFolder" @create="isCreating = true" />
    <div
      class="fm-pane-names"
      @dragover="heldFiles && $event.preventDefault()"
      @drop.prevent="giveTitle(heldFiles ?? [])"
    >
      <FmNames />
    </div>
    <FmBar ref="bar" data-tour="bar" @go="list.focusLine(0)" />
    <FmList ref="list" @move="emit('move', $event)" @rename-folder="renaming = $event" />
    <FmFolderName
      v-if="renaming"
      :title="$t('fileManager.folder.rename')"
      :action="$t('common.rename')"
      :name="renaming.name"
      @close="renaming = null"
      @save="renameFolder(renaming, $event)"
    />
    <FmFolderName
      v-if="isCreating"
      :title="$t('fileManager.folder.create')"
      :action="$t('fileManager.folder.make')"
      @close="isCreating = false"
      @save="createFolder"
    />
    <FmTitleWindow v-if="toTitle" :paths="toTitle" @close="toTitle = null" />
  </section>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { isKeyboardTrapped } from '@/composables/useFocusTrap'
import FmBar from './FmBar.vue'
import FmFolderName from './FmFolderName.vue'
import FmList from './FmList.vue'
import FmNames from './FmNames.vue'
import FmPath from './FmPath.vue'
import FmTitleWindow from './FmTitleWindow.vue'

/** A folder that is open: its path, its list, and the keys that act on it. */
defineProps({ label: { type: String, default: '' } })
const emit = defineEmits(['move'])
const pane = useFileManager()
const { active, isDuo, around, openSibling, climb, reload, tickedLines, named } = pane
const { listing, heldFiles, letFilesGo, over, overFolder, dropIn } = pane
const { cut, cutThese, uncut, paste, deleteTicked, renameFolder, createFolder } = pane
const bar = ref(null)
const list = ref(null)

// The folder being given another name, and whether one is being made.
const renaming = ref(null)
const isCreating = ref(false)
const openFolder = computed(() => ({
  path: listing.value.here,
  name: listing.value.here?.split('/').at(-1),
}))

// The files let go on the title, which get one of their own.
const toTitle = ref(null)
function giveTitle(some) {
  const paths = some.map(line => line.path).filter(path => named.value.has(path))
  letFilesGo()
  if (paths.length) toTitle.value = paths
}

/** The keys of the folder that is being used. Those of its lines are in the list. */
function onKeydown(event) {
  if (active.value !== pane || isKeyboardTrapped()) return
  if (event.target.closest('input, textarea, select')) return
  const is = (key, { alt = false, ctrl = false } = {}) =>
    event.key.toLowerCase() === key.toLowerCase() &&
    event.altKey === alt &&
    (event.ctrlKey || event.metaKey) === ctrl
  const act =
    (is('ArrowLeft', { alt: true }) && (() => openSibling(around.value?.previous))) ||
    (is('ArrowRight', { alt: true }) && (() => openSibling(around.value?.next))) ||
    (is('ArrowUp', { alt: true }) && climb) ||
    (is('Backspace') && climb) ||
    (is('F5') && reload) ||
    (is('Delete') && !event.repeat && deleteTicked) ||
    (is('x', { ctrl: true }) && tickedLines.value.length && (() => cutThese(tickedLines.value))) ||
    (is('v', { ctrl: true }) && cut.value.length && (() => paste())) ||
    (is('Escape') && cut.value.length && uncut) ||
    (is('f', { ctrl: true }) && (() => bar.value.focusFilter())) ||
    (is('ArrowDown') && !list.value.holdsFocus() && (() => list.value.focusLine(0)))
  if (!act) return
  // Alt and an arrow are also those of the browser, for its own pages.
  event.preventDefault()
  act()
}
onMounted(() => document.addEventListener('keydown', onKeydown))
onUnmounted(() => document.removeEventListener('keydown', onKeydown))
</script>

<style scoped>
.fm-pane {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--space-3);
  min-width: 0;
  min-height: 0;
}

/* Only listens: what it holds is laid out as if it were not there. */
.fm-pane-names {
  display: contents;
}

.fm-pane--duo {
  --fm-gutter: var(--space-3);

  padding: var(--space-3);
  background: var(--surface-1);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-card);
}

.fm-pane--duo.on {
  border-color: var(--accent-400);
}

.fm-pane--target {
  background: rgb(var(--accent-rgb), 0.08);
}
</style>
