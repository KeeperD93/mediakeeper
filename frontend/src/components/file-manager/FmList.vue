<template>
  <p v-if="error" class="fm-note fm-note--error" role="alert">
    {{ error }}
    <MkButton variant="ghost" size="sm" @click="reload">
      {{ $t('fileManager.list.retry') }}
    </MkButton>
  </p>
  <p v-if="unread" class="fm-note" role="alert">
    {{ unread }}
    <MkButton variant="ghost" size="sm" @click="reload">
      {{ $t('fileManager.list.retry') }}
    </MkButton>
  </p>
  <MkEmptyState
    v-if="arePlacesKnown && !places.length"
    :icon="FolderPlus"
    :title="$t('fileManager.list.noPlace')"
    :sub="$t('fileManager.list.noPlaceHint')"
  />
  <MkSpinner v-else-if="isWaiting" />
  <MkEmptyState
    v-else-if="!error && !lines.length && !showsOthers"
    :icon="FolderOpen"
    :title="$t(`fileManager.list.${whyEmpty}`)"
  />
  <div
    v-else
    ref="list"
    class="fm-list"
    data-tour="list"
    role="grid"
    :aria-label="$t('fileManager.list.title')"
    :aria-rowcount="lines.length"
    aria-multiselectable="true"
    @click.capture="ignoreSecondClick"
    @dblclick.capture="ignoreSecondClick"
    @keydown="onKeydown"
    @pointerdown="rectangle.start"
    @pointermove="rectangle.move"
    @pointerup="rectangle.stop"
    @pointercancel="rectangle.stop"
  >
    <div v-if="hasNames" class="fm-heads" role="row">
      <span />
      <span role="columnheader">{{ $t('fileManager.list.current') }}</span>
      <span />
      <span role="columnheader">{{ $t('fileManager.list.newName') }}</span>
      <span role="columnheader">{{ $t('fileManager.list.state') }}</span>
      <span role="columnheader" class="fm-heads-size">{{ $t('fileManager.bar.by.size') }}</span>
    </div>
    <FmLine
      v-for="(line, i) in shown"
      :key="line.path"
      ref="drawnLines"
      :line="line"
      :has-names="hasNames"
      :is-first-stop="i === stop"
      :is-target="target === line.path || over === line.path"
      @focusin="stop = i"
      @open="open(line)"
      @tick="tick(line.path, $event)"
      @menu="openMenu($event, line)"
      @drag="holdFiles($event, ticked.has(line.path) ? tickedLines : [line])"
      @hold="holdName($event, line.path)"
      @go="editBeside(i + $event)"
      @dragover="isOnFolder(line) ? overFolder($event, line.path) : aim($event, line)"
      @drop="isOnFolder(line) ? dropIn($event, line.path) : letGo($event, line)"
      @dragend="letAllGo"
    />
    <div v-if="shown.length < lines.length" ref="more" class="fm-more"><MkSpinner /></div>
    <template v-if="showsOthers">
      <div v-for="other in listing.others" :key="other.path" class="fm-other" role="row">
        <span role="gridcell" class="fm-other-name">{{ other.name }}</span>
        <span role="gridcell">{{ other.size === null ? '' : formatBytes(other.size) }}</span>
      </div>
      <p v-if="listing.unnamed" class="fm-note">
        {{ $t('fileManager.list.unnamed', { n: listing.unnamed }, listing.unnamed) }}
      </p>
    </template>
  </div>
  <div v-if="box" class="fm-rectangle" :style="box" />
  <FmMenu v-if="menu" v-bind="menu" @close="menu = null" />
  <FmTitleWindow v-if="titled" :paths="titled" @close="titled = null" />
  <FmSheet v-if="sheet.told.value" :sheet="sheet" :total="ownFiles.length" />
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { FolderOpen, FolderPlus } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import MkEmptyState from '@/components/common/MkEmptyState.vue'
import MkSpinner from '@/components/common/MkSpinner.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { SCOPE } from '@/constants/fileManager'
import { FILE_TYPE } from '@/constants/mediaManager'
import { useEndless } from '@/composables/file-manager/useEndless'
import { folderLeft } from '@/composables/file-manager/useFolder'
import { useFileSheet } from '@/composables/file-manager/useFileSheet'
import { useLineMenu } from '@/composables/file-manager/useLineMenu'
import { useListKeys } from '@/composables/file-manager/useListKeys'
import { useNameDrag } from '@/composables/file-manager/useNameDrag'
import { useRectangle } from '@/composables/file-manager/useRectangle'
import { formatBytes } from '@/utils/bytes'
import FmLine from './FmLine.vue'
import FmMenu from './FmMenu.vue'
import FmSheet from './FmSheet.vue'
import FmTitleWindow from './FmTitleWindow.vue'

const emit = defineEmits(['move', 'rename-folder'])
const {
  places,
  arePlacesKnown,
  spot,
  listing,
  isLoading,
  error,
  unreadPlaces,
  filter,
  hidesSettled,
  settled,
  lines,
  shown,
  showMore,
  showsOthers,
  ticked,
  tickedLines,
  tick,
  openFolder,
  reload,
  files,
  waitsForConsent,
  heldFiles,
  over,
  holdFiles,
  overFolder,
  letFilesGo,
  dropIn,
} = useFileManager()
const { t } = useI18n()

const whyEmpty = computed(() => {
  if (filter.value) return 'noMatch'
  return hidesSettled.value && settled.value.size ? 'allSettled' : 'empty'
})
// Read again, the list stays: only the first time has nothing to show.
const isWaiting = computed(
  () => !arePlacesKnown.value || (isLoading.value && !listing.value.items.length),
)
const unread = computed(() =>
  unreadPlaces.value.length
    ? t(
        'fileManager.list.unread',
        { names: unreadPlaces.value.join(', ') },
        unreadPlaces.value.length,
      )
    : '',
)

function open(line) {
  if (line.type !== FILE_TYPE.FOLDER) return tick(line.path)
  const { scope, path } = spot.value
  const above = scope === SCOPE.FOLDER && path ? `${path}/` : ''
  openFolder(line.place, above + line.name)
}

// The first click of a double one opens a folder: the second falls on what this one holds, which nobody aimed at.
let isJustOpened = false
watch(spot, () => (isJustOpened = true))
function ignoreSecondClick(event) {
  if (event.detail < 2) isJustOpened = false
  else if (isJustOpened) event.stopPropagation()
}

const list = ref(null)
// The new names, beside the files once there are any to name.
const hasNames = computed(() => files.value.length > 0 && !waitsForConsent.value)
const drawnLines = ref([])
async function editName(i) {
  const line = lines.value[i]
  if (line?.type === FILE_TYPE.FOLDER) return emit('rename-folder', line)
  if (!line || !hasNames.value) return
  await focusLine(i)
  drawnLines.value.find(one => one.$props.line.path === line.path)?.edit()
}
/** From a name to the next: the folders, above, are no part of it. */
const editBeside = i => editName(Math.max(i, lines.value.length - files.value.length))

// What a file holds, in a window that goes from one to the next.
const ownFiles = computed(() => lines.value.filter(one => one.type === FILE_TYPE.FILE))
const sheet = useFileSheet(ownFiles)
const tell = line => line?.type === FILE_TYPE.FILE && sheet.tell(line)

const { stop, focusLine, onKeydown } = useListKeys(list, { open, edit: editName, tell })
const { menu, titled, openMenu } = useLineMenu({
  open,
  edit: line => editName(lines.value.indexOf(line)),
  move: some => emit('move', some),
  tell,
})

// Back from a folder, the list is where it was left: on that folder, the keyboard too.
let left = null
watch(spot, (now, before) => (left = folderLeft(before, now)))
watch(listing, async () => {
  const at = left ? lines.value.findIndex(one => one.name === left) : -1
  if (listing.value.items.length) left = null
  if (at < 0) return
  await focusLine(at)
  document.activeElement.scrollIntoView?.({ block: 'center' })
})

const { held, target, holdName, aim, letGo } = useNameDrag()

/** A folder takes files, a file takes the name of another one. */
const isOnFolder = line => heldFiles.value !== null && line.type === FILE_TYPE.FOLDER
function letAllGo() {
  held.value = target.value = null
  letFilesGo()
}
const rectangle = useRectangle(list)
const { box } = rectangle

const more = ref(null)
useEndless(more, shown, showMore)

const holdsFocus = () => Boolean(list.value?.contains(document.activeElement))
defineExpose({ focusLine, holdsFocus })
</script>

<style scoped>
.fm-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  margin-inline: calc(-1 * var(--fm-gutter)); /* a rectangle is drawn from beside the lines */
  padding: var(--space-1) var(--fm-gutter);
}

.fm-rectangle {
  position: fixed;
  z-index: var(--z-modal);
  background: rgb(var(--accent-rgb), 0.16);
  border: 1px solid var(--accent-400);
  pointer-events: none;
}

.fm-heads {
  position: sticky;
  top: 0;
  z-index: var(--z-base);
  display: grid;
  grid-template-columns: 20px minmax(0, 0.75fr) 14px minmax(0, 1.4fr) 150px 72px 28px;
  gap: var(--space-3);
  padding: var(--space-1) var(--space-3);
  color: var(--text-muted);
  font-size: var(--text-xs);
  background: var(--bg-primary);
}

.fm-heads-size {
  text-align: right;
}

.fm-more {
  display: grid;
  place-items: center;
  padding: var(--space-4);
}

.fm-note {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  color: var(--color-warning);
}

.fm-note--error {
  color: var(--color-error);
}

.fm-other {
  display: flex;
  justify-content: space-between;
  gap: var(--space-4);
  padding: var(--space-2) var(--space-3);
  color: var(--text-muted);
}

.fm-other-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
