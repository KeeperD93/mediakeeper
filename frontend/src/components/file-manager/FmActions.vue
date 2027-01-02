<template>
  <div
    v-if="tickedLines.length || gesture"
    class="fm-actions"
    role="region"
    :aria-label="$t('fileManager.actions.title')"
  >
    <div v-if="gesture" class="fm-going">
      <span role="status">{{ told }}</span>
      <progress v-if="isBusy" :max="gesture.total || 1" :value="gesture.done" :aria-label="told" />
      <MkButton v-if="isBusy" variant="ghost" size="sm" @click="stopGesture">
        {{ $t('fileManager.gesture.stop') }}
      </MkButton>
      <template v-else>
        <MkButton
          v-if="gesture.undoable"
          variant="ghost"
          size="sm"
          aria-keyshortcuts="Control+Z"
          @click="undoGesture(gesture)"
        >
          {{ $t('fileManager.undo.do') }}
        </MkButton>
        <MkButton
          variant="icon"
          size="sm"
          icon="x"
          :aria-label="$t('common.close')"
          @click="putAside"
        />
      </template>
    </div>
    <div v-if="tickedLines.length && !isBusy" class="fm-can">
      <strong>
        {{ $t('fileManager.bar.ticked', { n: tickedLines.length }, tickedLines.length) }}
      </strong>
      <MkButton
        v-if="tickedFolders.length && isOnePlace"
        variant="ghost"
        size="sm"
        @click="openTogether(tickedFolders.map(one => one.name))"
      >
        {{ $t('fileManager.actions.together') }}
      </MkButton>
      <MkButton
        v-if="tickedFolders.length && isOnePlace"
        variant="ghost"
        size="sm"
        @click="extract()"
      >
        {{ $t('fileManager.extract.do') }}
      </MkButton>
      <MkButton variant="ghost" size="sm" @click="emit('move')">
        {{ $t('fileManager.actions.move') }}
      </MkButton>
      <MkButton
        variant="ghost"
        size="sm"
        class="fm-delete"
        aria-keyshortcuts="Delete"
        @click="deleteThese()"
      >
        {{ $t('common.delete') }}
      </MkButton>
      <MkButton v-if="toRename.length" size="sm" @click="renameHere">
        {{ $t('fileManager.actions.rename', { n: toRename.length }, toRename.length) }}
      </MkButton>
      <MkButton v-if="toPutAway.length" size="sm" @click="emit('put-away')">
        {{
          $t(toRename.length ? 'fileManager.actions.renameAndMove' : 'fileManager.actions.putAway')
        }}
      </MkButton>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { GESTURE_STATUS, SCOPE } from '@/constants/fileManager'

const emit = defineEmits(['move', 'put-away'])
const {
  spot,
  tickedLines,
  tickedFolders,
  toRename,
  toPutAway,
  openTogether,
  gesture,
  isBusy,
  stopGesture,
  putAside,
  renameHere,
  extract,
  deleteThese,
  undoGesture,
} = useFileManager()
const { t } = useI18n()

// Folders of several places are not opened, nor emptied, together.
const isOnePlace = computed(() => spot.value.scope === SCOPE.FOLDER)
const told = computed(() => {
  const { kind, status, done, total } = gesture.value
  if (isBusy.value) return t(`fileManager.gesture.going.${kind}`, { done, total })
  const sentence = t(`fileManager.gesture.over.${kind}`, { n: done }, done)
  const rest = total - done
  if (status === GESTURE_STATUS.STOPPED)
    return `${sentence} ${t('fileManager.gesture.stopped', { n: rest }, rest)}`
  return rest ? `${sentence} ${t('fileManager.gesture.failed', { n: rest }, rest)}` : sentence
})
</script>

<style scoped>
.fm-actions {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  background: var(--overlay-bg);
  border: 1px solid var(--border-intense);
  border-radius: var(--radius-card);
  box-shadow: var(--shadow-popover);
}

.fm-going,
.fm-can {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.fm-can strong,
.fm-going span {
  margin-right: auto;
  color: var(--text-primary);
}

.fm-going progress {
  width: 220px;
  height: 6px;
  overflow: hidden;
  appearance: none;
  background: var(--surface-3);
  border: 0;
  border-radius: var(--radius-pill);
}

/* Each browser has its own name for the bar: in one rule, none would read the others. */
.fm-going progress::-webkit-progress-bar {
  background: transparent;
}

.fm-going progress::-webkit-progress-value {
  background: var(--accent-500);
}

.fm-going progress::-moz-progress-bar {
  background: var(--accent-500);
}

.fm-delete {
  color: var(--color-error);
}
</style>
