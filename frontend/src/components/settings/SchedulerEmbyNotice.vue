<template>
  <div role="status">
    <p v-if="reason" class="sen-notice">
      <PlugZap :size="16" aria-hidden="true" />
      <span>
        {{ $t(reason.key, { code: reason.code }) }} {{ $t('scheduler.embyAway.waiting') }}
      </span>
    </p>
  </div>
</template>

<script setup>
import { PlugZap } from 'lucide-vue-next'

// Of `useEmbyOutage`, null while Emby works.
defineProps({ reason: { type: Object, default: null } })
</script>

<style scoped>
.sen-notice {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin: 0 0 16px;
  padding: 10px 14px;
  border: 1px solid rgb(var(--color-warning-rgb), 0.3);
  border-radius: var(--radius-card);
  background: rgb(var(--color-warning-rgb), 0.12);
  color: var(--color-warning-light);
  font-size: var(--text-sm);
  line-height: var(--lh-snug);
}
.sen-notice svg {
  flex-shrink: 0;
}
.sen-notice span {
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
