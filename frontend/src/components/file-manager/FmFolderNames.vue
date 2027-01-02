<template>
  <FmWindow
    :title="$t('fileManager.folderNames.title', { n: rows.length }, rows.length)"
    is-wide
    @close="emit('close')"
  >
    <p class="fm-fn-hint">{{ $t('fileManager.folderNames.hint') }}</p>
    <p v-if="error" role="alert" class="fm-fn-error">{{ error }}</p>
    <ul class="fm-fn-list">
      <li v-for="row in rows" :key="row.path">
        <input
          v-model="row.isTicked"
          type="checkbox"
          :disabled="!canGive(row)"
          :aria-label="$t('fileManager.folderNames.tick', { name: row.current })"
        />
        <span class="fm-fn-current">{{ row.current }}</span>
        <ArrowRight :size="14" aria-hidden="true" />
        <input
          class="fm-fn-name"
          :value="row.name"
          maxlength="255"
          :aria-label="$t('fileManager.folderNames.newName', { name: row.current })"
          @input="type(row, $event.target.value)"
        />
        <span class="fm-fn-state" :class="`fm-fn-state--${row.state}`" :title="reasonOf(row)">
          {{ stateOf(row) }}
        </span>
      </li>
    </ul>
    <template #actions>
      <MkButton variant="ghost" @click="emit('close')">{{ $t('common.cancel') }}</MkButton>
      <MkButton :disabled="!toRename.length" @click="rename">
        {{ $t('fileManager.folderNames.do', { n: toRename.length }, toRename.length) }}
      </MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { ArrowRight } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { useFolderNames } from '@/composables/file-manager/useFolderNames'
import { GESTURE, NAME_STATE } from '@/constants/fileManager'
import FmWindow from './FmWindow.vue'

/** The names of several folders, proposed from what they hold: nothing is renamed until somebody says so. */
const props = defineProps({ folders: { type: Array, required: true } })
const emit = defineEmits(['close'])
const { naming, run } = useFileManager()
const { t } = useI18n()
const { rows, isReading, error, read, type, toRename } = useFolderNames(props.folders, naming.value)

const canGive = ({ name, current }) => Boolean(name.trim()) && name.trim() !== current
const isWaiting = ({ state }) => state === NAME_STATE.WAITING
const stateOf = row => {
  if (isWaiting(row) && !isReading.value) return t('fileManager.state.unknown')
  return t(row.why ? `fileManager.why.${row.why}` : `fileManager.state.${row.state}`)
}
const reasonOf = ({ why }) => (why ? t(`fileManager.whyLong.${why}`) : undefined)

function rename() {
  const lines = toRename.value.map(({ path, name }) => ({ path, name: name.trim() }))
  emit('close')
  run(GESTURE.RENAME, lines)
}
onMounted(read)
</script>

<style scoped>
.fm-fn-hint {
  margin: 0 0 var(--space-3);
}

.fm-fn-error {
  color: var(--color-error);
}

.fm-fn-list {
  display: grid;
  gap: var(--space-2);
  max-height: 60vh;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}

.fm-fn-list li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto minmax(0, 1.2fr) 130px;
  gap: var(--space-2);
  align-items: center;
  accent-color: var(--accent-500);
}

.fm-fn-current {
  overflow: hidden;
  color: var(--text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fm-fn-name {
  min-width: 0;
  height: 32px;
  padding: 0 var(--space-3);
  color: var(--text-primary);
  font-size: var(--text-sm);
  background: var(--surface-2);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-input);
}

.fm-fn-state {
  color: var(--text-muted);
  font-size: var(--text-xs);
}

.fm-fn-state--sure,
.fm-fn-state--done {
  color: var(--color-success);
}

.fm-fn-state--check {
  color: var(--color-warning);
}

.fm-fn-name:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
