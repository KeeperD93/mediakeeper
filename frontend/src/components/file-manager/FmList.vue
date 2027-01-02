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
    :title="$t(filter ? 'fileManager.list.noMatch' : 'fileManager.list.empty')"
  />
  <div
    v-else
    ref="list"
    class="fm-list"
    role="grid"
    :aria-label="$t('fileManager.list.title')"
    :aria-rowcount="lines.length"
    aria-multiselectable="true"
    @keydown="onKeydown"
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
      :is-target="target === line.path"
      @focusin="stop = i"
      @open="open(line)"
      @tick="tick(line.path, $event)"
      @menu="openMenu($event, line)"
      @hold="holdName($event, line.path)"
      @go="editName(i + $event)"
      @dragover="aim($event, line)"
      @drop="letGo($event, line)"
      @dragend="held = target = null"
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
  <FmMenu v-if="menu" v-bind="menu" @close="menu = null" />
  <FmTitleWindow v-if="titled" :paths="titled" @close="titled = null" />
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { FolderOpen, FolderPlus } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import MkEmptyState from '@/components/common/MkEmptyState.vue'
import MkSpinner from '@/components/common/MkSpinner.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { SCOPE } from '@/constants/fileManager'
import { FILE_TYPE } from '@/constants/mediaManager'
import { useLineMenu } from '@/composables/file-manager/useLineMenu'
import { useNameDrag } from '@/composables/file-manager/useNameDrag'
import { formatBytes } from '@/utils/bytes'
import FmLine from './FmLine.vue'
import FmMenu from './FmMenu.vue'
import FmTitleWindow from './FmTitleWindow.vue'

const emit = defineEmits(['move'])
const {
  places,
  arePlacesKnown,
  spot,
  listing,
  isLoading,
  error,
  unreadPlaces,
  filter,
  lines,
  shown,
  showMore,
  showsOthers,
  ticked,
  tick,
  tickAll,
  untick,
  openFolder,
  climb,
  reload,
  files,
  waitsForConsent,
} = useFileManager()
const { t } = useI18n()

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

// One line at a time takes the Tab key; the arrows go from one to the next.
const list = ref(null)
const stop = ref(0)
watch([spot, filter], () => (stop.value = 0))

const lineAt = i => list.value?.querySelectorAll('.fm-line')[i]
async function focusLine(i) {
  const at = Math.max(0, Math.min(i, lines.value.length - 1))
  while (at >= shown.value.length) showMore()
  await nextTick()
  stop.value = at
  lineAt(at)?.focus()
}
// The new names, beside the files once there are any to name.
const hasNames = computed(() => files.value.length > 0 && !waitsForConsent.value)
const drawnLines = ref([])
async function editName(i) {
  // The folders, above, have none.
  const at = Math.max(i, lines.value.length - files.value.length)
  if (at >= lines.value.length) return
  await focusLine(at)
  const { path } = lines.value[at]
  drawnLines.value.find(one => one.$props.line.path === path)?.edit()
}

const { menu, titled, openMenu } = useLineMenu({
  open,
  edit: line => editName(lines.value.indexOf(line)),
  move: some => emit('move', some),
})

const { held, target, holdName, aim, letGo } = useNameDrag()

const holdsFocus = () => Boolean(list.value?.contains(document.activeElement))

const PAGE = 15
function onKeydown(event) {
  // In the name of a file, a key writes.
  if (event.target.closest('input') || event.altKey) return
  const isCtrl = event.ctrlKey || event.metaKey
  const steps = {
    ArrowDown: 1,
    ArrowUp: -1,
    PageDown: PAGE,
    PageUp: -PAGE,
    Home: -Infinity,
    End: Infinity,
  }
  const line = lines.value[stop.value]
  let act
  if (event.key in steps) act = () => goBy(steps[event.key], event.shiftKey)
  else if (event.key === ' ') act = () => tick(line.path, { isRange: event.shiftKey })
  else if (event.key === 'Enter') act = () => open(line)
  else if (event.key === 'Escape') act = untick
  else if (event.key === 'F2' && hasNames.value) act = () => editName(stop.value)
  else if (event.key === 'Backspace') act = climb
  else if (isCtrl && event.key.toLowerCase() === 'a') act = tickAll
  if (!act) return
  event.preventDefault()
  event.stopPropagation()
  act()
}
async function goBy(by, isRange) {
  const start = lines.value[stop.value].path
  if (isRange && !ticked.value.has(start)) tick(start)
  await focusLine(stop.value + by)
  if (isRange) tick(lines.value[stop.value].path, { isRange: true })
}

// The rest is drawn as the end of the list comes near.
const more = ref(null)
const watcher = new IntersectionObserver(([entry]) => entry.isIntersecting && showMore(), {
  rootMargin: '600px',
})
watch(more, element => {
  watcher.disconnect()
  if (element) watcher.observe(element)
})
watch(shown, async () => {
  // Still in sight once drawn: nothing crosses the edge again to ask for more.
  await nextTick()
  if (more.value) {
    watcher.unobserve(more.value)
    watcher.observe(more.value)
  }
})
onBeforeUnmount(() => watcher.disconnect())

defineExpose({ focusLine, holdsFocus })
</script>

<style scoped>
.fm-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: var(--space-1);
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
