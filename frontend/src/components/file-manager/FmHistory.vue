<template>
  <FmWindow :title="$t('fileManager.history.title')" is-wide @close="emit('close')">
    <MkSpinner v-if="isReading" />
    <p v-else-if="error" role="alert" class="fm-his-error">{{ error }}</p>
    <MkEmptyState
      v-else-if="!all.length"
      size="sm"
      :icon="History"
      :title="$t('fileManager.history.empty')"
    />
    <ul v-else class="fm-his">
      <li v-for="one in all" :key="one.id">
        <div class="fm-his-one">
          <button
            type="button"
            class="fm-his-open"
            :aria-expanded="opened === one.id"
            @click="open(one)"
          >
            <b>{{ $t(`fileManager.gesture.over.${one.kind}`, { n: one.done }, one.done) }}</b>
            <small>
              {{
                [
                  localizedDateTime(one.asked_at),
                  one.by ?? $t('fileManager.history.gone'),
                  stateOf(one),
                ]
                  .filter(Boolean)
                  .join(' · ')
              }}
            </small>
          </button>
          <MkButton
            v-if="one.undoable"
            variant="ghost"
            size="sm"
            :disabled="isBusy"
            @click="takeBack(one)"
          >
            {{ $t('fileManager.undo.do') }}
          </MkButton>
        </div>
        <template v-if="opened === one.id">
          <FmGestureLines v-if="lines" :lines="lines" />
          <MkSpinner v-else size="sm" />
        </template>
      </li>
    </ul>
    <template #actions>
      <RouterLink v-if="hasTrash" class="fm-his-trash" :to="TRASH">
        {{ $t('fileManager.history.trash') }}
      </RouterLink>
      <MkButton v-if="all.length" variant="ghost" @click="forget">
        {{ $t('fileManager.history.forget') }}
      </MkButton>
      <MkButton @click="emit('close')">{{ $t('common.close') }}</MkButton>
    </template>
  </FmWindow>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { History } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import MkEmptyState from '@/components/common/MkEmptyState.vue'
import MkSpinner from '@/components/common/MkSpinner.vue'
import { useConfirm } from '@/composables/useConfirm'
import { useFileManager } from '@/composables/file-manager/useFileManager'
import { mediaManagerFailureMessage } from '@/composables/mediaManagerErrors'
import { GESTURE, GESTURE_STATUS } from '@/constants/fileManager'
import { localizedDateTime } from '@/utils/datetime'
import FmGestureLines from './FmGestureLines.vue'
import FmWindow from './FmWindow.vue'

const emit = defineEmits(['close'])
const { listGestures, forgetGestures, readLines, undoGesture, isBusy } = useFileManager()
const { t } = useI18n()
const confirm = useConfirm()

/** Where what was deleted waits, and can be taken back one file at a time. */
const TRASH = { path: '/duplicates', query: { tab: 'trash' } }
const all = ref([])
const hasTrash = computed(() => all.value.some(one => one.kind === GESTURE.TRASH))
const isReading = ref(true)
const error = ref('')
const opened = ref(null)
const lines = ref(null)

async function read() {
  try {
    all.value = await listGestures()
    error.value = ''
  } catch (e) {
    console.error('[FmHistory.read]', e)
    error.value = mediaManagerFailureMessage(e)
  } finally {
    isReading.value = false
  }
}
async function open(one) {
  opened.value = opened.value === one.id ? null : one.id
  lines.value = null
  if (!opened.value) return
  const found = await readLines(one)
  if (opened.value === one.id) lines.value = found
}
const stateOf = ({ status, total, done }) =>
  status === GESTURE_STATUS.DONE
    ? ''
    : t(`fileManager.history.states.${status}`, { n: total - done }, total - done)

async function takeBack(one) {
  await undoGesture(one)
  read()
}
async function forget() {
  const isAgreed = await confirm({
    title: t('fileManager.history.forgetTitle'),
    message: t('fileManager.history.forgetMessage'),
    confirmLabel: t('fileManager.history.forget'),
    variant: 'warn',
  })
  if (!isAgreed) return
  try {
    await forgetGestures()
  } catch (e) {
    console.error('[FmHistory.forget]', e)
    error.value = mediaManagerFailureMessage(e)
  }
  read()
}
onMounted(read)
</script>

<style scoped>
.fm-his-trash {
  align-self: center;
  margin-right: auto;
  color: var(--accent-400);
}

.fm-his {
  display: grid;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.fm-his-one {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.fm-his-open {
  display: grid;
  flex: 1;
  padding: var(--space-2) var(--space-3);
  color: var(--text-secondary);
  text-align: left;
  background: none;
  border: 0;
  border-radius: var(--radius-btn);
  cursor: pointer;
}

@media (hover: hover) {
  .fm-his-open:hover {
    background: var(--surface-2);
  }
}

.fm-his-open b {
  color: var(--text-primary);
  font-size: var(--text-sm);
}

.fm-his-open small {
  color: var(--text-muted);
}

.fm-his-error {
  color: var(--color-error);
}

.fm-his-open:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
</style>
