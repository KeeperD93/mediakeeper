<template>
  <div
    class="fm-line"
    :class="{
      on: isTicked,
      'fm-line--names': hasNames && !isFolder,
      'fm-line--folder': isFolder,
      'fm-line--target': isTarget,
      'fm-line--cut': cutPaths.has(line.path),
    }"
    role="row"
    :aria-selected="isTicked"
    :tabindex="isFirstStop ? 0 : -1"
    @click="onClick"
    @dblclick="isFolder && emit('open')"
    @contextmenu.prevent="emit('menu', { x: $event.clientX, y: $event.clientY })"
  >
    <span
      role="gridcell"
      class="fm-box"
      :class="{ on: isTicked }"
      @click.stop="tickFrom($event, true)"
    >
      <Check v-if="isTicked" :size="13" :stroke-width="3" aria-hidden="true" />
    </span>
    <span
      role="gridcell"
      class="fm-name"
      :title="line.name"
      draggable="true"
      @dragstart="emit('drag', $event)"
    >
      <Folder v-if="isFolder" :size="16" aria-hidden="true" />
      <button
        v-if="isFolder"
        type="button"
        class="fm-open"
        tabindex="-1"
        @click.stop="emit('open')"
      >
        {{ line.name }}
      </button>
      <span v-else class="fm-file">{{ line.name }}</span>
      <i v-if="where" class="fm-tag fm-tag--where" :title="where">{{ where }}</i>
      <i v-if="isNewFile" class="fm-tag fm-tag--new">{{ $t('fileManager.list.new') }}</i>
    </span>
    <template v-if="hasNames">
      <ArrowRight v-if="!isFolder" class="fm-arrow" :size="14" aria-hidden="true" />
      <FmNewName
        v-if="!isFolder"
        ref="newName"
        :line="line"
        :can-move="named.get(line.path)?.name != null"
        @hold="emit('hold', $event)"
        @go="emit('go', $event)"
      />
    </template>
    <span v-if="isFolder" role="gridcell" class="fm-extract">
      <button
        v-if="canExtract"
        type="button"
        tabindex="-1"
        @click.stop="extract([line])"
        @dblclick.stop
      >
        {{ $t('fileManager.extract.do') }}
      </button>
    </span>
    <span role="gridcell" class="fm-size">{{ isFolder ? '' : formatBytes(line.size) }}</span>
    <span role="gridcell">
      <button
        type="button"
        class="fm-line-more"
        tabindex="-1"
        aria-haspopup="menu"
        :aria-label="$t('fileManager.line.more', { name: line.name })"
        @click.stop="openMenu"
        @dblclick.stop
      >
        <Ellipsis :size="16" aria-hidden="true" />
      </button>
    </span>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { ArrowRight, Check, Ellipsis, Folder } from 'lucide-vue-next'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { NEW_FILE_MS, SCOPE } from '@/constants/fileManager'
import { FILE_TYPE } from '@/constants/mediaManager'
import { formatBytes } from '@/utils/bytes'
import FmNewName from './FmNewName.vue'

const props = defineProps({
  line: { type: Object, required: true },
  isFirstStop: { type: Boolean, default: false },
  // Whether the list shows the new names, and a name held by the mouse is over this line.
  hasNames: { type: Boolean, default: false },
  isTarget: { type: Boolean, default: false },
})
const emit = defineEmits(['open', 'tick', 'menu', 'drag', 'hold', 'go'])
const { spot, ticked, named, extract, cutPaths } = useFileManager()

const isFolder = computed(() => props.line.type === FILE_TYPE.FOLDER)
const isTicked = computed(() => ticked.value.has(props.line.path))
// Its files go to the folder that is open: of every place at once, there is none.
const canExtract = computed(() => spot.value.scope === SCOPE.FOLDER)
const isNewFile = computed(
  () => !isFolder.value && Date.now() - props.line.mtime * 1000 < NEW_FILE_MS,
)
// Where it is from, when the list holds more than one folder.
const where = computed(
  () =>
    (spot.value.scope === SCOPE.ALL && props.line.placeLabel) ||
    (spot.value.scope === SCOPE.TOGETHER && props.line.folder) ||
    '',
)

const tickFrom = (event, isAdded) =>
  emit('tick', {
    isRange: event.shiftKey,
    isAlone: !isAdded && !event.ctrlKey && !event.metaKey && !event.shiftKey,
  })
const onClick = event => tickFrom(event, false)

function openMenu(event) {
  const { right, bottom } = event.currentTarget.getBoundingClientRect()
  emit('menu', { x: right, y: bottom })
}

const newName = ref(null)
defineExpose({ edit: () => newName.value?.edit() })
</script>

<style scoped>
.fm-line {
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr) 72px 28px;
  align-items: center;
  gap: var(--space-3);
  min-height: 38px;
  padding: 0 var(--space-3);
  border: 1px solid transparent;
  border-radius: var(--radius-btn);
  cursor: default;
  user-select: none; /* Shift and a click tick lines, they do not select text */
}

@media (hover: hover) {
  .fm-line:hover {
    background: var(--surface-2);
  }
}

.fm-line.on {
  background: rgb(var(--accent-rgb), 0.16);
}

.fm-line--names {
  grid-template-columns: 20px minmax(0, 0.75fr) 14px minmax(0, 1.4fr) 150px 72px 28px;
}

.fm-line--target {
  background: rgb(var(--accent-rgb), 0.24);
  border-color: var(--accent-400);
}

.fm-line--cut {
  opacity: 0.5;
}

.fm-line--folder {
  grid-template-columns: 20px minmax(0, 1fr) auto 72px 28px;
}

.fm-extract button {
  height: 26px;
  padding: 0 var(--space-3);
  color: var(--text-secondary);
  font-size: var(--text-xs);
  background: var(--surface-3);
  border: 0;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

@media (hover: hover) {
  .fm-extract button:hover {
    color: var(--text-primary);
    background: rgb(var(--accent-rgb), 0.3);
  }
}

.fm-arrow {
  color: var(--text-faint);
}

.fm-line-more {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  color: var(--text-muted);
  background: none;
  border: 0;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

@media (hover: hover) {
  .fm-line-more:hover {
    color: var(--text-primary);
    background: var(--surface-3);
  }
}

.fm-line:focus-visible {
  border-color: var(--accent-400);
  outline: none;
}

.fm-box {
  display: grid;
  place-items: center;
  width: 18px;
  height: 18px;
  color: var(--color-on-accent);
  border: 1.5px solid var(--border-ghost-hover);
  border-radius: var(--radius-input);
  cursor: pointer;
}

.fm-box.on {
  background: var(--accent-600);
  border-color: var(--accent-600);
}

.fm-name {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
}

.fm-open,
.fm-file {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fm-open {
  padding: 0;
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  background: none;
  border: 0;
  cursor: pointer;
}

@media (hover: hover) {
  .fm-open:hover {
    text-decoration: underline;
  }
}

.fm-tag {
  flex: none;
  padding: 0 var(--space-2);
  color: var(--text-muted);
  font-size: var(--text-2xs);
  font-style: normal;
  line-height: 1.6;
  background: var(--surface-3);
  border-radius: var(--radius-sm);
}

/* The name of the file comes first: a long one of its folder gives way. */
.fm-tag--where {
  flex: 0 1 auto;
  max-width: 45%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fm-tag--new {
  color: var(--color-info-light);
  background: rgb(var(--color-info-rgb), 0.15);
}

.fm-size {
  color: var(--text-muted);
  font-size: var(--text-xs);
  text-align: right;
}
</style>
