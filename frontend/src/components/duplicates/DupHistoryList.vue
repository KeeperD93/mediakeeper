<template>
  <MkEmptyState
    v-if="!history.length"
    :title="$t('duplicates.noHistory')"
    :sub="$t('duplicates.historyHint')"
  />
  <div v-else class="doub-history">
    <div v-for="h in history" :key="h.id" class="hist-row">
      <div class="hist-icon" :class="lookOf(h).tone">
        <component :is="lookOf(h).icon" class="ic-sm" />
      </div>
      <div class="hist-info">
        <div class="hist-title">{{ h.title || $t('common.unknown') }}</div>
        <div class="hist-file">{{ h.filename || '' }}</div>
      </div>
      <div class="hist-meta">
        <span v-if="LOOKS[h.action]" class="hist-action" :class="lookOf(h).tone">
          {{ $t(`duplicates.historyActions.${h.action}`) }}
        </span>
        <span class="hist-size">{{ formatBytes(h.size_bytes) }}</span>
        <span class="hist-date">{{ fmtDate(h.created_at) }}</span>
      </div>
    </div>
  </div>
  <div v-if="hasMore" class="doub-load-more">
    <button class="doub-btn doub-btn-secondary" :disabled="loadingMore" @click="emit('load-more')">
      {{ $t('common.loadMore') }}
    </button>
  </div>
</template>

<script setup>
import { Check, Trash2, Undo2, X } from 'lucide-vue-next'
import MkEmptyState from '@/components/common/MkEmptyState.vue'
import { HISTORY_ACTION } from '@/constants/duplicateTrash'
import { formatBytes } from '@/utils/bytes'
import { fmtDate } from '@/utils/duplicates'

defineProps({
  history: { type: Array, default: () => [] },
  hasMore: { type: Boolean, default: false },
  loadingMore: { type: Boolean, default: false },
})
const emit = defineEmits(['load-more'])

const LOOKS = {
  [HISTORY_ACTION.TRASHED]: { icon: Trash2, tone: 'hist-wait' },
  [HISTORY_ACTION.RESTORED]: { icon: Undo2, tone: 'hist-keep' },
  [HISTORY_ACTION.DELETED]: { icon: X, tone: 'hist-del' },
}
const lookOf = ({ action }) => LOOKS[action] ?? { icon: Check, tone: 'hist-keep' }
</script>
