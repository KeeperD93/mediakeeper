<template>
  <div v-if="backups.length" class="sub-backup-notice" role="status">
    <Archive :size="14" class="sub-backup-icon" />
    <div class="sub-backup-body">
      {{
        $t(
          'subtitles.backupKept',
          { count: backups.length, days: backups[0].kept_days },
          backups.length,
        )
      }}
      <ul class="sub-backup-list">
        <li v-for="b in backups" :key="b.file_name">{{ b.file_name }}</li>
      </ul>
    </div>
  </div>
</template>

<script setup>
import { Archive } from 'lucide-vue-next'

defineProps({
  // The copies kept by the track removals of this screen: { file_name, kept_days }.
  backups: { type: Array, default: () => [] },
})
</script>

<style scoped>
.sub-backup-notice {
  display: flex;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  margin: var(--space-2) 0;
  border-radius: var(--radius-btn);
  font-size: var(--text-xs);
  background: rgb(var(--color-info-rgb), 0.08);
  border: 1px solid rgb(var(--color-info-rgb), 0.2);
  color: var(--text-secondary);
}
.sub-backup-icon {
  flex-shrink: 0;
  color: var(--color-info);
}
.sub-backup-body {
  min-width: 0;
}
.sub-backup-list {
  max-height: 120px;
  margin: var(--space-1) 0 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
  font-family: var(--font-mono);
  overflow-wrap: anywhere;
}
</style>
