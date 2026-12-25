<template>
  <span v-if="standing.unlocked" class="tst tst--held">
    <Check :size="14" aria-hidden="true" />
    {{
      standing.unlocked_at
        ? $t('portal.admin.debug.heldSince', { date: localizedDate(standing.unlocked_at) })
        : $t('portal.admin.debug.heldNoDate')
    }}
  </span>
  <span v-else-if="hidden" class="tst">{{ $t('portal.admin.debug.notHeld') }}</span>
  <span v-else class="tst">
    <span class="tst-bar" aria-hidden="true">
      <span class="tst-fill" :style="{ width: `${filled}%` }" />
    </span>
    {{ localizedNumber(standing.progress) }} / {{ localizedNumber(standing.threshold) }}
  </span>
</template>

<script setup>
import { computed } from 'vue'
import { Check } from 'lucide-vue-next'
import { localizedDate } from '@/utils/datetime'
import { localizedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  /** How far the member is on this trophy, as the server says it. */
  standing: { type: Object, required: true },
  /** A secret trophy nobody revealed: how far tells what it counts. */
  hidden: { type: Boolean, default: false },
})

const filled = computed(() =>
  Math.floor((100 * props.standing.progress) / props.standing.threshold),
)
</script>

<style scoped>
.tst {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
  white-space: nowrap;
}
.tst--held {
  color: var(--color-success);
}
.tst-bar {
  width: 48px;
  height: 4px;
  overflow: hidden;
  background: var(--border-intense);
  border-radius: var(--radius-pill);
}
.tst-fill {
  display: block;
  height: 100%;
  background: var(--accent-400);
}
</style>
