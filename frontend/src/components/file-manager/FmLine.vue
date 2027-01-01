<template>
  <div
    class="fm-line"
    :class="{ on: isTicked, 'fm-line--folder': isFolder }"
    role="row"
    :aria-selected="isTicked"
    :tabindex="isFirstStop ? 0 : -1"
    @click="onClick"
    @dblclick="isFolder && emit('open')"
  >
    <span
      role="gridcell"
      class="fm-box"
      :class="{ on: isTicked }"
      @click.stop="tickFrom($event, true)"
    >
      <Check v-if="isTicked" :size="13" :stroke-width="3" aria-hidden="true" />
    </span>
    <span role="gridcell" class="fm-name" :title="line.name">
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
      <i v-if="where" class="fm-tag">{{ where }}</i>
      <i v-if="isNewFile" class="fm-tag fm-tag--new">{{ $t('fileManager.list.new') }}</i>
    </span>
    <span role="gridcell" class="fm-size">{{ isFolder ? '' : formatBytes(line.size) }}</span>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { Check, Folder } from 'lucide-vue-next'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { NEW_FILE_MS, SCOPE } from '@/constants/fileManager'
import { FILE_TYPE } from '@/constants/mediaManager'
import { formatBytes } from '@/utils/bytes'

const props = defineProps({
  line: { type: Object, required: true },
  isFirstStop: { type: Boolean, default: false },
})
const emit = defineEmits(['open', 'tick'])
const { spot, ticked } = useFileManager()

const isFolder = computed(() => props.line.type === FILE_TYPE.FOLDER)
const isTicked = computed(() => ticked.value.has(props.line.path))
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
</script>

<style scoped>
.fm-line {
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr) 80px;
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
