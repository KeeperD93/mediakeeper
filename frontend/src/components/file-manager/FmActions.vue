<template>
  <div
    v-if="ticked.length || cut.length || gesture"
    ref="bar"
    class="fm-actions"
    role="region"
    tabindex="-1"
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
        <MkButton v-if="emptied.length" variant="ghost" size="sm" @click="active.deleteEmptied()">
          {{ $t('fileManager.emptied.do', { n: emptied.length }, emptied.length) }}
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
    <div v-if="cut.length && !isBusy" class="fm-going">
      <span role="status">{{ $t('fileManager.cut.told', { n: cut.length }, cut.length) }}</span>
      <MkButton
        size="sm"
        :disabled="!hereOf(active)"
        aria-keyshortcuts="Control+V"
        @click="active.paste()"
      >
        {{ $t('fileManager.cut.paste') }}
      </MkButton>
      <MkButton
        variant="icon"
        size="sm"
        icon="x"
        :aria-label="$t('fileManager.cut.forget')"
        @click="uncut"
      />
    </div>
    <div v-if="ticked.length && !isBusy" class="fm-can">
      <strong>{{ $t('fileManager.bar.ticked', { n: ticked.length }, ticked.length) }}</strong>
      <MkButton
        v-if="folders.length && isOnePlace"
        variant="ghost"
        size="sm"
        @click="active.openTogether(ticked.map(one => one.name))"
      >
        {{ $t('fileManager.actions.together') }}
      </MkButton>
      <MkButton
        v-if="folders.length && isOnePlace"
        variant="ghost"
        size="sm"
        @click="active.extract()"
      >
        {{ $t('fileManager.extract.do') }}
      </MkButton>
      <MkButton
        v-if="folders.length"
        variant="ghost"
        size="sm"
        @click="emit('name-folders', folders)"
      >
        {{ $t('fileManager.actions.nameFolders') }}
      </MkButton>
      <MkButton variant="ghost" size="sm" @click="emit('move', ticked)">
        {{ $t('fileManager.actions.move') }}
      </MkButton>
      <MkButton
        variant="ghost"
        size="sm"
        class="fm-delete"
        aria-keyshortcuts="Delete"
        @click="active.deleteThese()"
      >
        {{ $t('common.delete') }}
      </MkButton>
      <MkButton
        v-if="facing"
        size="sm"
        :disabled="!canCross"
        @click="active.moveTo(hereOf(facing))"
      >
        {{ $t('fileManager.duo.across', { n: ticked.length }, ticked.length) }}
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
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import MkButton from '@/components/common/MkButton.vue'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { GESTURE_STATUS, SCOPE } from '@/constants/fileManager'

const emit = defineEmits(['move', 'put-away', 'name-folders'])
const { active, facing, cut, uncut } = useFileManager()
const { gesture, isBusy, stopGesture, putAside, undoGesture, emptied } = useFileManager()
// Files are only named in the first list, and when it is alone.
const { toRename, toPutAway, renameHere } = useFileManager()
const { t } = useI18n()

// What is ticked in the folder that is being used.
const ticked = computed(() => active.value.tickedLines.value)
const folders = computed(() => active.value.tickedFolders.value)
// Folders of several places are not opened, nor emptied, together.
const isOnePlace = computed(() => active.value.spot.value.scope === SCOPE.FOLDER)
/** Its path on the disk. Several folders opened together have none. */
const hereOf = pane => pane.listing.value.here
const canCross = computed(() => {
  const there = hereOf(facing.value)
  return Boolean(there) && there !== hereOf(active.value)
})
// The window, or the button, a gesture was asked from is gone: the keyboard goes to what is said of it.
const bar = ref(null)
watch(isBusy, async () => {
  await nextTick()
  if (document.activeElement === document.body) bar.value?.focus()
})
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
  outline: none;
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
