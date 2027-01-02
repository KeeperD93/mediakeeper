<template>
  <div class="doub-kpis">
    <div class="doub-kpi glass-kpi">
      <span class="kpi-val doub-kpi-err">{{ activeCount }}</span>
      <span class="kpi-label">{{ $t('duplicates.activeDuplicates') }}</span>
    </div>
    <div class="doub-kpi glass-kpi">
      <span class="kpi-val doub-kpi-warn">{{ reclaimable }}</span>
      <span class="kpi-label">{{ $t('duplicates.reclaimableSpace') }}</span>
    </div>
    <div class="doub-kpi glass-kpi">
      <span class="kpi-val doub-kpi-ok">{{ deletedCount }}</span>
      <span class="kpi-label">{{ $t('duplicates.cleanedFiles') }}</span>
    </div>
    <div class="doub-kpi glass-kpi">
      <span class="kpi-val doub-kpi-info">{{ formatBytes(freedBytes) }}</span>
      <span class="kpi-label">{{ $t('duplicates.totalFreedSpace') }}</span>
    </div>
    <div class="doub-kpi glass-kpi">
      <span class="kpi-val doub-kpi-warn">
        {{ trashBytes === null ? '—' : formatBytes(trashBytes) }}
      </span>
      <span class="kpi-label">{{ $t('duplicates.trash.kpi') }}</span>
    </div>
  </div>
</template>

<script setup>
import { formatBytes } from '@/utils/bytes'

defineProps({
  activeCount: { type: Number, default: 0 },
  reclaimable: { type: String, required: true },
  deletedCount: { type: Number, default: 0 },
  freedBytes: { type: Number, default: 0 },
  // null while the trash was not read.
  trashBytes: { type: Number, default: null },
})
</script>
