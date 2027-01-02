<template>
  <div
    class="mm-overlay"
    :class="{ show: fileMetaModal.show }"
    :inert="!fileMetaModal.show"
    @click.self="closeFileMeta"
  >
    <div
      ref="metaPanelRef"
      class="mm-modal mm-modal-560"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="titleId"
      tabindex="-1"
    >
      <h3 :id="titleId">
        <Info />
        {{ $t('mediaManager.metadataTitle') }}
      </h3>
      <div class="mm-modal-body mm-meta-body">
        <div v-if="fileMetaModal.loading" class="mm-state">
          <MkSpinner size="sm" />
          <span>{{ $t('mediaManager.analyzingFile') }}</span>
        </div>
        <template v-else-if="fileMetaModal.file">
          <MMFileSheet
            :file="fileMetaModal.file"
            :data="fileMetaModal.data"
            :parsed="fileMetaModal.parsed"
          />
          <div v-if="!fileMetaModal.data && !fileMetaModal.parsed" class="mm-state mm-state-cannot">
            <span class="mm-state-cannot-text">{{ $t('mediaManager.cannotAnalyze') }}</span>
          </div>
        </template>
      </div>
      <div class="mm-modal-footer">
        <button class="mm-btn-sm" @click="closeFileMeta">{{ $t('common.close') }}</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, useId } from 'vue'
import { useMediaManager } from '@/composables/useMediaManager'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { Info } from 'lucide-vue-next'
import MkSpinner from '@/components/common/MkSpinner.vue'
import MMFileSheet from './MMFileSheet.vue'

const { fileMetaModal, closeFileMeta } = useMediaManager()
const metaPanelRef = ref(null)
const titleId = useId()
useFocusTrap({
  active: computed(() => fileMetaModal.value.show),
  containerRef: metaPanelRef,
  onEscape: closeFileMeta,
})
</script>

<style scoped>
/* Modal size */
.mm-modal-560 {
  width: 560px;
}
/* Body scroll height */
.mm-meta-body {
  max-height: 560px;
}
/* "Cannot analyze" empty state */
.mm-state-cannot {
  padding: 0.5rem 0;
}
.mm-state-cannot-text {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
</style>
