<template>
  <section class="params-section">
    <h3 class="params-section-title">{{ $t('backup.retentionTitle') }}</h3>
    <p class="params-section-desc">{{ $t('backup.retentionDesc') }}</p>
    <div class="backup-retention-row">
      <select
        class="backup-retention-select mk-select-chevron"
        :value="retentionMode"
        :aria-label="$t('backup.retentionModeLabel')"
        @change="emit('mode-change', $event.target.value)"
      >
        <option :value="BACKUP_RETENTION_MODE.DAYS">{{ $t('backup.retentionByDays') }}</option>
        <option :value="BACKUP_RETENTION_MODE.COUNT">{{ $t('backup.retentionByCount') }}</option>
        <option :value="BACKUP_RETENTION_MODE.OFF">{{ $t('backup.retentionOff') }}</option>
      </select>
      <template v-if="retentionMode === BACKUP_RETENTION_MODE.DAYS">
        <input
          :value="retentionDays"
          type="number"
          min="1"
          :max="BACKUP_RETENTION_MAX_DAYS"
          class="backup-retention-input"
          :aria-label="$t('backup.retentionDaysLabel')"
          @input="emit('update:retentionDays', Number($event.target.value))"
        />
        <span class="backup-retention-unit">{{ $t('backup.retentionDaysUnit') }}</span>
      </template>
      <template v-if="retentionMode === BACKUP_RETENTION_MODE.COUNT">
        <input
          :value="retentionCount"
          type="number"
          min="1"
          :max="BACKUP_RETENTION_MAX_COUNT"
          class="backup-retention-input"
          :aria-label="$t('backup.retentionCountLabel')"
          @input="emit('update:retentionCount', Number($event.target.value))"
        />
        <span class="backup-retention-unit">{{ $t('backup.retentionCountUnit') }}</span>
      </template>
      <label v-if="retentionMode !== BACKUP_RETENTION_MODE.OFF" class="backup-retention-keep">
        <input
          type="checkbox"
          class="backup-retention-keep-box"
          :checked="keepLastComplete"
          @change="emit('update:keepLastComplete', $event.target.checked)"
        />
        <span>
          {{ $t('backup.keepLastComplete') }}
          <span class="backup-retention-keep-hint">{{ $t('backup.keepLastCompleteHint') }}</span>
        </span>
      </label>
      <button type="button" class="backup-retention-save" @click="emit('save')">
        {{ $t('common.save') }}
      </button>
    </div>
  </section>
</template>

<script setup>
import {
  BACKUP_RETENTION_MAX_COUNT,
  BACKUP_RETENTION_MAX_DAYS,
  BACKUP_RETENTION_MODE,
} from '@/constants/backup'

defineProps({
  retentionMode: { type: String, default: BACKUP_RETENTION_MODE.DAYS },
  retentionDays: { type: Number, default: 30 },
  retentionCount: { type: Number, default: 10 },
  keepLastComplete: { type: Boolean, default: true },
})
const emit = defineEmits([
  'mode-change',
  'update:retentionDays',
  'update:retentionCount',
  'update:keepLastComplete',
  'save',
])
</script>

<style scoped>
.backup-retention-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 12px 14px;
  background: var(--bg-primary);
  border: 0.5px solid var(--border);
  border-radius: var(--radius-btn);
}
/* Touch-sized on phones, compact from tablets up. */
.backup-retention-select,
.backup-retention-input,
.backup-retention-save {
  min-height: var(--touch-target);
}
@media (min-width: 768px) {
  .backup-retention-select,
  .backup-retention-input,
  .backup-retention-save {
    min-height: auto;
  }
}
/* Longhands only: .mk-select-chevron owns the chevron image and padding-right. */
.backup-retention-select {
  padding-block: 7px;
  padding-left: 12px;
  border-radius: var(--radius-input);
  border: 0.5px solid var(--border);
  background-color: var(--bg-tertiary);
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-family: inherit;
  cursor: pointer;
}
.backup-retention-input {
  width: 70px;
  padding: 7px 10px;
  border-radius: var(--radius-input);
  border: 0.5px solid var(--border);
  background: var(--bg-tertiary);
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-family: inherit;
  text-align: center;
}
.backup-retention-input:focus {
  outline: none;
  border-color: var(--accent-500);
}
.backup-retention-unit {
  font-size: var(--text-sm);
  color: var(--text-muted);
}
.backup-retention-save {
  padding: 7px 16px;
  border-radius: var(--radius-btn);
  background: var(--accent-600);
  color: var(--color-on-accent);
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  border: none;
  cursor: pointer;
  font-family: inherit;
  margin-left: auto;
}
.backup-retention-keep {
  display: flex;
  flex-basis: 100%;
  align-items: flex-start;
  gap: 10px;
  min-height: var(--touch-target);
  padding-top: 10px;
  border-top: 0.5px solid var(--border);
  color: var(--text-primary);
  font-size: var(--text-sm);
  cursor: pointer;
}
.backup-retention-keep-box {
  flex-shrink: 0;
  width: 15px;
  height: 15px;
  margin-top: 2px;
  accent-color: var(--accent-500);
  cursor: pointer;
}
.backup-retention-keep-hint {
  display: block;
  color: var(--text-muted);
  font-size: var(--text-2xs);
}
@media (hover: hover) {
  .backup-retention-save:hover {
    background: var(--accent-500);
  }
}
</style>
