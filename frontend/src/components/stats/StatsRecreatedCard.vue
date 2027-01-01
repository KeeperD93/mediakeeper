<template>
  <div class="glass-card tool-card tool-card-excl">
    <div class="tool-head">
      <Link2 :size="18" class="tool-ico-accent" />
      <h3 class="tool-title">{{ $t('stats.recreated.title') }}</h3>
    </div>
    <p class="tool-desc">{{ $t('stats.recreated.desc') }}</p>

    <div role="status">
      <div v-if="status" class="tool-status" :class="status.type">{{ status.text }}</div>
    </div>

    <ul v-if="report && paired" class="rc-list">
      <li v-for="row in report.details" :key="row.item_id" class="rc-row">
        {{ row.title }}
      </li>
    </ul>

    <details v-if="skipped.length" class="rc-skipped">
      <summary>
        <ChevronRight class="rc-chevron" :size="14" aria-hidden="true" />
        {{ $t('stats.recreated.skipped', { n: skippedCount }, skippedCount) }}
      </summary>
      <ul class="rc-list">
        <li v-for="row in skipped" :key="row.item_id" class="rc-row">
          {{ row.title }} — {{ $t(`stats.recreated.reasons.${row.reason}`) }}
        </li>
        <li v-if="unnamed > 0" class="rc-row">
          {{ $t('stats.recreated.more', { n: unnamed }, unnamed) }}
        </li>
      </ul>
    </details>

    <div class="rc-actions">
      <MkButton
        class="tool-action"
        variant="ghost"
        icon="refresh-cw"
        :loading="running"
        @click="look"
      >
        {{ $t('stats.recreated.look') }}
      </MkButton>
      <MkButton
        v-if="paired"
        class="tool-action"
        variant="primary"
        icon="check"
        :loading="running"
        @click="relink"
      >
        {{ $t('stats.recreated.relink') }}
      </MkButton>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { ChevronRight, Link2 } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { useStatsRecreated } from '@/composables/useStatsRecreated'

const { running, report, status, paired, skipped, skippedCount, look, relink } = useStatsRecreated()
const unnamed = computed(() => skippedCount.value - skipped.value.length)
</script>

<style scoped>
/* The card itself is styled by assets/styles/stats-view.css, with the others. */
.rc-list {
  margin: 0 0 var(--space-2-5);
  padding-left: var(--space-5);
  font-size: var(--text-2xs);
  color: var(--text-secondary);
  line-height: var(--lh-normal);
}
.rc-row {
  list-style: disc;
}
.rc-skipped {
  margin-bottom: var(--space-2-5);
  font-size: var(--text-2xs);
  color: var(--text-muted);
}
.rc-skipped summary {
  cursor: pointer;
  min-height: var(--touch-target);
  display: flex;
  align-items: center;
  gap: var(--space-1);
}
.rc-chevron {
  flex-shrink: 0;
  transition: transform var(--duration-base) var(--ease-out);
}
.rc-skipped[open] .rc-chevron {
  transform: rotate(90deg);
}
@media (min-width: 768px) {
  .rc-skipped summary {
    min-height: auto;
  }
}
@media (prefers-reduced-motion: reduce) {
  .rc-chevron {
    transition: none;
  }
}
.rc-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2-5);
}
</style>
