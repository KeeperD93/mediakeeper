<template>
  <DupUnread
    v-if="read === false"
    :message="$t('duplicates.trash.unread')"
    @retry="emit('retry')"
  />
  <MkSpinner v-else-if="!read" />
  <template v-else>
    <p v-for="notice in notices" :key="notice" class="doub-notice" role="status">{{ notice }}</p>
    <MkEmptyState
      v-if="!items.length"
      :icon="Trash2"
      :title="$t('duplicates.trash.empty')"
      :sub="$t(`duplicates.trash.${settings.on ? 'emptyHint' : 'emptyOff'}`)"
    />
    <template v-else>
      <div class="trash-head">
        <div>
          <p class="trash-sum">
            {{ $t('duplicates.trash.summary', { count: files, size: formatBytes(bytes) }, files) }}
          </p>
          <p class="trash-hint">{{ $t('duplicates.trash.hint') }}</p>
        </div>
        <button class="doub-btn doub-btn-danger" :disabled="busy" @click="emit('empty')">
          <Trash2 class="ic" />
          {{ $t('duplicates.trash.emptyAction') }}
        </button>
      </div>
      <ul class="trash-list">
        <DupTrashRow
          v-for="entry in items"
          :key="entry.id"
          :entry="entry"
          :busy="busy"
          @restore="emit('restore', entry)"
          @delete="emit('delete', entry)"
        />
      </ul>
    </template>
  </template>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Trash2 } from 'lucide-vue-next'
import MkEmptyState from '@/components/common/MkEmptyState.vue'
import MkSpinner from '@/components/common/MkSpinner.vue'
import DupTrashRow from '@/components/duplicates/DupTrashRow.vue'
import DupUnread from '@/components/duplicates/DupUnread.vue'
import { TRASH_STATE } from '@/constants/duplicateTrash'
import { formatBytes } from '@/utils/bytes'

const props = defineProps({
  items: { type: Array, default: () => [] },
  bytes: { type: Number, default: 0 },
  // null until the server answers, false when it could not be read. ``settings`` comes with it.
  read: { type: Boolean, default: null },
  silent: { type: Array, default: () => [] },
  task: { type: String, default: null },
  settings: { type: Object, default: null },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['retry', 'restore', 'delete', 'empty'])
const { t } = useI18n()

// A file that left by another way has a line, and takes no place.
const files = computed(
  () => props.items.filter(({ state }) => state !== TRASH_STATE.MISSING).length,
)
// What the list alone would leave to guess.
const notices = computed(() => {
  const { items, silent, task, settings } = props
  return [
    silent.length && t('duplicates.trash.silent', { folders: silent.join(', ') }, silent.length),
    items.length && !settings.on && t('duplicates.trash.offNotEmpty'),
    items.length && task && t(`duplicates.trash.task.${task}`),
  ].filter(Boolean)
})
</script>
