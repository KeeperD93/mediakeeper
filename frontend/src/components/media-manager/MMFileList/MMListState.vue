<template>
  <div v-if="loading" class="mm-state">
    <MkSpinner size="sm" />
    <span>{{ $t('mediaManager.loading') }}</span>
  </div>
  <div v-else-if="error !== null" class="mm-state" role="alert">
    <TriangleAlert :size="24" />
    <span class="mm-state-title">{{ $t('mediaManager.listUnreadable') }}</span>
    <span>{{ error }}</span>
    <button class="mm-btn-sm" @click="$emit('retry')">
      <RefreshCw />
      {{ $t('mediaManager.retry') }}
    </button>
  </div>
  <div v-else class="mm-state">
    <span v-if="noMatch">{{ $t('common.noResults') }}</span>
    <span v-else-if="hidden">
      {{ $t('mediaManager.onlyHidden', { count: hidden }, hidden) }}
    </span>
    <span v-else>{{ $t('mediaManager.noFiles') }}</span>
  </div>
</template>

<script setup>
import { RefreshCw, TriangleAlert } from 'lucide-vue-next'
import MkSpinner from '@/components/common/MkSpinner.vue'

/** What stands in place of the list: it loads, it could not be read, or nothing in it can be shown. */
defineProps({
  loading: { type: Boolean, required: true },
  // Why the folder could not be read, ``null`` when it was.
  error: { type: String, default: null },
  // Entries the server left out of the list.
  hidden: { type: Number, required: true },
  // The filter typed above matches nothing.
  noMatch: { type: Boolean, required: true },
})
defineEmits(['retry'])
</script>

<style scoped>
.mm-state {
  text-align: center;
}
.mm-state-title {
  color: var(--text-primary);
}
</style>
