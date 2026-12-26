<template>
  <router-link :to="{ name: PORTAL_TAB.WRAPPED }" class="yl">
    <CalendarDays :size="22" class="yl-icon" aria-hidden="true" />
    <span class="yl-text">
      <span class="yl-title">{{ $t('portal.wrapped.title') }}</span>
      <span class="yl-hint">{{ $t('portal.wrapped.fromProfile') }}</span>
    </span>
    <ChevronRight :size="18" aria-hidden="true" />
  </router-link>
</template>

<script setup>
import { CalendarDays, ChevronRight } from 'lucide-vue-next'
import { PORTAL_TAB } from '@/constants/portal'
</script>

<style scoped>
.yl {
  display: flex;
  align-items: center;
  gap: var(--portal-space-3);
  min-height: var(--portal-touch-target);
  margin-bottom: var(--portal-space-5);
  padding: var(--portal-space-3) var(--portal-space-4);
  color: var(--portal-text-body-muted);
  text-decoration: none;
  background: var(--portal-row-me-bg);
  border: var(--portal-border-width) solid var(--portal-border-default);
  border-radius: var(--portal-radius-lg);
}
.yl-icon {
  flex-shrink: 0;
  color: var(--portal-accent-light);
}
.yl-text {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--portal-space-0-5);
  min-width: 0;
}
.yl-title {
  font-size: var(--portal-text-base);
  font-weight: var(--portal-font-bold);
  color: var(--portal-text-primary);
}
.yl-hint {
  font-size: var(--portal-text-sm);
}
.yl:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
@media (hover: hover) {
  .yl:hover {
    background: var(--portal-surface-4);
  }
}
</style>
