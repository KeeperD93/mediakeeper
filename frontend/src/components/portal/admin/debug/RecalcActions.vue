<template>
  <ul class="rac">
    <li v-for="action in actions" :key="action.id" class="rac-row">
      <button
        type="button"
        class="pt-debug-btn"
        :class="action.look"
        :disabled="busy || Boolean(action.missing)"
        :aria-describedby="`${hintId}-${action.id}`"
        @click="$emit(action.id)"
      >
        {{ action.label }}
      </button>
      <p :id="`${hintId}-${action.id}`" class="pt-debug-sub rac-hint">
        {{ action.hint }}
        <strong v-if="action.missing && !busy" class="rac-missing">{{ action.missing }}</strong>
      </p>
    </li>
  </ul>
</template>

<script setup>
import { computed, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { RECALC_WORK } from '@/constants/fullRecalc'
import { localizedDate } from '@/utils/datetime'

const props = defineProps({
  status: { type: Object, required: true },
  /** Null until the server told: nothing is held back for it, that refuses by itself. */
  readiness: { type: Object, default: null },
  simulation: { type: Object, default: null },
  busy: { type: Boolean, default: false },
})
defineEmits(Object.values(RECALC_WORK))

const { t } = useI18n()
const hintId = useId()
const text = (key, named) => t(`portal.admin.debug.recalc.${key}`, named)

const isOpen = computed(() => props.readiness?.portal_closed === false)

const applyMissing = computed(() => {
  if (!props.simulation) return text('needSimulation')
  if (props.readiness?.zone_chosen === false) return text('needZone')
  return isOpen.value ? text('needClosedPortal') : ''
})
const undoMissing = computed(() => {
  if (!props.status.undoable) return text('nothingToUndo')
  return isOpen.value ? text('needClosedPortal') : ''
})

const actions = computed(() => [
  {
    id: RECALC_WORK.SIMULATE,
    label: text(props.simulation ? 'simulateAgain' : 'simulate'),
    hint: text('simulateHint'),
    look: 'pt-debug-btn--primary',
  },
  {
    id: RECALC_WORK.APPLY,
    label: t('common.apply'),
    hint: text('applyHint'),
    look: 'pt-debug-btn--danger',
    missing: applyMissing.value,
  },
  {
    id: RECALC_WORK.UNDO,
    label: text('undo'),
    hint: props.status.undoable
      ? `${text('undoHint')} ${text('undoUntil', { date: localizedDate(props.status.undoable.until, { dateStyle: 'long' }) })}`
      : text('undoHint'),
    look: 'pt-debug-btn--danger',
    missing: undoMissing.value,
  },
])
</script>

<style scoped>
.rac {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  margin: 0;
  padding: 0;
  list-style: none;
}
.rac-row {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}
.rac-hint {
  max-width: 70ch;
}
.rac-missing {
  font-weight: var(--font-medium);
  color: var(--color-warning);
}
@media (min-width: 768px) {
  .rac-row {
    display: grid;
    grid-template-columns: 200px minmax(0, 1fr);
    gap: var(--space-4);
    align-items: center;
  }
}
</style>
