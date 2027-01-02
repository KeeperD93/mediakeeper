<template>
  <div class="fm-places">
    <nav class="fm-tabs" data-tour="places" :aria-label="$t('fileManager.places.title')">
      <button
        v-for="(place, i) in places"
        :key="place.key"
        type="button"
        class="fm-tab"
        :class="{
          on: isOpen(place),
          held: held === place.key,
          'fm-tab--target': target === i || over === place.path,
        }"
        :aria-current="isOpen(place) || undefined"
        aria-keyshortcuts="Alt+ArrowLeft Alt+ArrowRight"
        draggable="true"
        @click="openFolder(place.key)"
        @contextmenu.prevent="openMenu($event, place)"
        @keydown.alt.left.stop.prevent="shift($event, i, -1)"
        @keydown.alt.right.stop.prevent="shift($event, i, 1)"
        @dragstart="hold($event, place.key)"
        @dragover="heldFiles ? overFolder($event, place.path) : aim($event, i)"
        @drop.prevent="heldFiles ? dropIn($event, place.path) : letGo(i)"
        @dragend="held = null"
      >
        <Folder :size="15" aria-hidden="true" />
        {{ place.label }}
      </button>
      <button
        v-if="places.length > 1"
        type="button"
        class="fm-tab"
        :class="{ on: spot.scope === SCOPE.ALL }"
        :aria-current="spot.scope === SCOPE.ALL || undefined"
        @click="openAll"
      >
        <LayoutGrid :size="15" aria-hidden="true" />
        {{ $t('fileManager.places.all') }}
      </button>
      <button type="button" class="fm-tab fm-tab--add" @click="isAdding = true">
        <Plus :size="15" aria-hidden="true" />
        {{ $t('fileManager.places.add') }}
      </button>
    </nav>
    <MkButton
      variant="ghost"
      size="sm"
      class="fm-duo-button"
      data-tour="duo"
      :aria-pressed="isDuo"
      :disabled="!places.length"
      @click="toggleDuo"
    >
      {{ $t('fileManager.duo.title') }}
    </MkButton>
    <MkButton variant="ghost" size="sm" data-tour="history" @click="emit('show-history')">
      {{ $t('fileManager.history.title') }}
    </MkButton>
    <MkButton
      variant="icon"
      size="sm"
      icon="keyboard"
      :aria-label="$t('fileManager.keys.title')"
      :title="$t('fileManager.keys.title')"
      @click="areKeysShown = true"
    />
    <MkButton
      variant="icon"
      size="sm"
      icon="circle-question-mark"
      :aria-label="$t('fileManager.tour.start')"
      :title="$t('fileManager.tour.start')"
      @click="emit('show-around')"
    />
    <FmVersionSwitch data-tour="version" />
    <FmMenu v-if="menu" v-bind="menu" @close="menu = null" />
    <FmPlaceAdd v-if="isAdding" @close="isAdding = false" />
    <FmKeys v-if="areKeysShown" @close="areKeysShown = false" />
  </div>
</template>

<script setup>
import { nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Folder, LayoutGrid, Plus, RefreshCw, X } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { useFolderTrash } from '@/composables/useFolderTrash'
import { SCOPE } from '@/constants/fileManager'
import { TOAST_TYPE } from '@/constants/toast'
import FmKeys from './FmKeys.vue'
import FmMenu from './FmMenu.vue'
import FmPlaceAdd from './FmPlaceAdd.vue'
import FmVersionSwitch from './FmVersionSwitch.vue'

const emit = defineEmits(['show-history', 'show-around'])
const { places, spot, openFolder, openAll, movePlace, forgetPlace } = useFileManager()
const { isDuo, toggleDuo, heldFiles, over, overFolder, dropIn } = useFileManager()
const { t } = useI18n()
const confirm = useConfirm()
const { apiPost } = useApi()
const { showToast } = useToast()
const saidOfTrash = useFolderTrash()
const isAdding = ref(false)
const areKeysShown = ref(false)
const menu = ref(null)

const isOpen = place => spot.value.scope !== SCOPE.ALL && spot.value.place?.key === place.key

// A tab held by the mouse, and the rank it would take.
const held = ref(null)
const target = ref(null)
function hold(event, key) {
  held.value = key
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', key) // Firefox starts no drag without data
}
function aim(event, i) {
  if (!held.value) return
  event.preventDefault()
  target.value = i
}
function letGo(i) {
  if (held.value) movePlace(held.value, i)
  held.value = target.value = null
}
async function shift(event, i, by) {
  const tab = event.currentTarget
  movePlace(places.value[i].key, i + by)
  // Moved on the page, it would lose the keyboard.
  await nextTick()
  tab.focus()
}

function openMenu(event, place) {
  menu.value = {
    x: event.clientX,
    y: event.clientY,
    label: place.label,
    items: [
      { label: t('fileManager.places.lookAgain'), icon: RefreshCw, act: lookAgain },
      { label: t('fileManager.places.forget'), icon: X, act: () => forget(place) },
    ],
  }
}
/** The media server looks at its libraries by itself after each gesture: this is for what came otherwise. */
async function lookAgain() {
  try {
    const { error } = await apiPost('/api/emby/refresh')
    if (error) throw new Error(error)
    showToast(t('fileManager.places.looking'), TOAST_TYPE.OK)
  } catch (e) {
    console.error('[FmPlaces.lookAgain]', e)
    showToast(t('fileManager.places.notLooking'), TOAST_TYPE.ERR)
  }
}
async function forget(place) {
  const isAgreed = await confirm({
    title: t('fileManager.places.forgetTitle', { name: place.label }),
    message: t('fileManager.places.forgetMessage'),
    confirmLabel: t('fileManager.places.forget'),
    variant: 'warn',
    detail: { pending: t('duplicates.trash.folderReading'), text: saidOfTrash(place.path) },
  })
  if (isAgreed) forgetPlace(place.key)
}
</script>

<style scoped>
.fm-places {
  display: flex;
  align-items: flex-start;
  gap: var(--space-4);
}

.fm-duo-button[aria-pressed='true'] {
  color: var(--text-primary);
  background: rgb(var(--accent-rgb), 0.18);
  border-color: var(--accent-400);
}

.fm-tabs {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.fm-tab {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  height: 32px;
  padding: 0 var(--space-3);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  background: var(--surface-2);
  border: 1px solid transparent;
  border-radius: var(--radius-btn);
  cursor: pointer;
  transition: var(--transition-bg);
}

@media (hover: hover) {
  .fm-tab:hover {
    background: var(--surface-3);
  }
}

.fm-tab.on {
  color: var(--text-primary);
  background: rgb(var(--accent-rgb), 0.18);
  border-color: rgb(var(--accent-rgb), 0.5);
}

.fm-tab.held {
  opacity: var(--opacity-disabled);
}

.fm-tab--target {
  border-color: var(--accent-400);
}

.fm-tab--add {
  color: var(--text-muted);
  background: none;
}

.fm-tab:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
