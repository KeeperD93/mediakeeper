<template>
  <div class="rpr">
    <p class="rpr-title">
      <MkSpinner size="sm" inline aria-hidden="true" />
      {{ $t(`portal.admin.debug.recalc.running.${job.work}`) }}
    </p>
    <p class="pt-debug-sub">{{ $t(`portal.admin.debug.recalc.step.${job.step}`) }}</p>
    <!-- Told by the bar: read aloud at each member, it would never stop. -->
    <p v-if="job.total" class="pt-debug-sub rpr-count" aria-hidden="true">{{ count }}</p>
    <progress
      class="rpr-bar"
      :value="job.total ? job.done : undefined"
      :max="job.total || undefined"
      :aria-label="$t(`portal.admin.debug.recalc.running.${job.work}`)"
      :aria-valuetext="job.total ? count : undefined"
    />
    <p v-if="isLost" class="pt-debug-warn">{{ $t('portal.admin.debug.recalc.lost') }}</p>
    <p v-else class="pt-debug-sub">{{ $t('portal.admin.debug.recalc.goesOn') }}</p>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import MkSpinner from '@/components/common/MkSpinner.vue'
import { localizedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  /** The work that runs, as the server tells it. */
  job: { type: Object, required: true },
  /** The server did not answer the last question. */
  isLost: { type: Boolean, default: false },
})

const { t } = useI18n()
const count = computed(() =>
  t('portal.admin.debug.recalc.count', {
    done: localizedNumber(props.job.done),
    total: localizedNumber(props.job.total),
  }),
)
</script>

<style scoped>
.rpr {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-3);
  background: var(--bg-tertiary);
  border-radius: var(--radius-sm);
}
.rpr-title {
  display: flex;
  gap: var(--space-2);
  align-items: center;
  margin: 0;
  font-size: var(--text-sm);
  font-weight: var(--font-bold);
  color: var(--text-primary);
}
.rpr-count {
  font-variant-numeric: tabular-nums;
}
.rpr-bar {
  width: 100%;
  height: var(--space-2);
  accent-color: var(--accent-500);
}
</style>
