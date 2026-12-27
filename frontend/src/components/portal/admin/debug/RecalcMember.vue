<template>
  <li class="rme">
    <button
      type="button"
      class="rme-head"
      :aria-expanded="isOpen"
      :aria-controls="panelId"
      @click="isOpen = !isOpen"
    >
      <ChevronRight class="rme-chevron" :size="16" aria-hidden="true" />
      <span class="rme-who">
        <span class="rme-name">{{ row.display_name ?? `#${row.user_id}` }}</span>
        <span v-if="row.username" class="rme-login">@{{ row.username }}</span>
      </span>
      <span class="rme-moves" :class="{ 'rme-moves--down': row.level_after < row.level }">
        {{ change('level', row.level, row.level_after) }}
      </span>
      <span class="rme-moves">{{ change('xp', row.xp, row.xp_after) }}</span>
      <span class="rme-counts">
        <span
          v-for="part in parts"
          :key="part.id"
          class="rme-count"
          :class="`rme-count--${part.id}`"
        >
          {{ $t(`portal.admin.debug.recalc.fact.${part.id}`) }} {{ part.rows.length }}
        </span>
      </span>
    </button>

    <div v-if="isOpen" :id="panelId" class="rme-panel">
      <section v-for="part in parts" :key="part.id" :data-part="part.id">
        <h5 class="rme-label">{{ part.title }}</h5>
        <p v-if="part.id === 'given'" class="pt-debug-sub rme-hint">
          {{ $t('portal.admin.debug.recalc.givenHint') }}
        </p>
        <ul class="rme-rows">
          <RecalcTrophy
            v-for="one in part.rows"
            :key="one.id"
            :trophy="trophyOf(one.id)"
            :text="one.text"
            :is-secret="part.tells && isSecret(one.id)"
            :can-keep="part.id === 'taken'"
            :kept="part.id === 'taken' && isKept(row.user_id, one.id)"
            @reveal="$emit('reveal', one.id)"
            @keep="isLeft => $emit('keep', one.id, isLeft)"
          />
        </ul>
      </section>
      <p v-if="row.takes_off.length" class="pt-debug-sub">
        {{ $t('portal.admin.debug.recalc.takesOff', { what: takenOff }) }}
      </p>
      <p v-if="row.series_to_find" class="pt-debug-sub">
        {{
          $t('portal.admin.debug.recalc.seriesToFind', { n: localizedNumber(row.series_to_find) })
        }}
      </p>
    </div>
  </li>
</template>

<script setup>
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronRight } from 'lucide-vue-next'
import RecalcTrophy from '@/components/portal/admin/debug/RecalcTrophy.vue'
import { useRecalcWording } from '@/composables/portal/useRecalcWording'
import { localizedDate } from '@/utils/datetime'
import { localizedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  /** What the simulation says of one member. */
  row: { type: Object, required: true },
  trophies: { type: Array, required: true },
  revealed: { type: Set, required: true },
  isKept: { type: Function, required: true },
})
defineEmits(['reveal', 'keep'])

const { t } = useI18n()
const panelId = useId()
const isOpen = ref(false)
const text = (key, named) => t(`portal.admin.debug.recalc.${key}`, named)
const { trophyOf, isSecret, takenText, keptText } = useRecalcWording(
  () => props.trophies,
  () => props.revealed,
)

const change = (key, from, to) =>
  from === to
    ? t(`portal.admin.debug.${key}`, { n: localizedNumber(to) })
    : t(`portal.admin.debug.${key}Change`, {
        from: localizedNumber(from),
        to: localizedNumber(to),
      })
const day = at => (at ? localizedDate(at) : text('noDate'))

const told = {
  taken: takenText,
  given: one => (one.at ? t('portal.admin.debug.heldSince', { date: day(one.at) }) : day(null)),
  redated: one => text('fromTo', { from: day(one.was), to: day(one.at) }),
  kept: one => keptText(one.reason),
  notReviewed: () => '',
  lower: one =>
    text('fromTo', { from: localizedNumber(one.shown), to: localizedNumber(one.found) }),
}

const parts = computed(() =>
  [
    { id: 'taken', all: props.row.taken, tells: true },
    { id: 'given', all: props.row.given },
    { id: 'redated', all: props.row.redated },
    { id: 'kept', all: props.row.kept, tells: true },
    { id: 'notReviewed', all: props.row.not_reviewed.map(id => ({ achievement_id: id })) },
    // How far one is tells what it counts, as why it goes does.
    { id: 'lower', all: props.row.lower, tells: true },
  ]
    .filter(({ all }) => all.length)
    .map(({ id, all, tells = false }) => ({
      id,
      tells,
      // Why each stays is what this one is read for.
      title: text(id === 'kept' ? 'keptList' : `fact.${id}`),
      rows: all.map(one => ({ id: one.achievement_id, text: told[id](one) })),
    })),
)

const takenOff = computed(() =>
  props.row.takes_off.map(column => text(`decoration.${column}`)).join(', '),
)
</script>

<style scoped>
.rme + .rme {
  border-top: var(--border-width-thin) solid var(--border);
}
.rme-head {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--space-1) var(--space-2);
  align-items: center;
  width: 100%;
  min-height: var(--touch-target);
  padding: var(--space-2) var(--space-1);
  font-family: inherit;
  font-size: var(--text-xs);
  color: var(--text-muted);
  text-align: left;
  cursor: pointer;
  background: none;
  border: none;
  border-radius: var(--radius-sm);
}
.rme-head:focus-visible {
  outline: var(--focus-ring);
  outline-offset: calc(-1 * var(--focus-ring-width));
}
@media (hover: hover) {
  .rme-head:hover {
    background: var(--surface-1);
  }
}
.rme-chevron {
  transition: var(--transition-transform);
}
.rme-head[aria-expanded='true'] .rme-chevron {
  transform: rotate(90deg);
}
.rme-who {
  display: flex;
  flex-wrap: wrap;
  gap: 0 var(--space-2);
  align-items: baseline;
  min-width: 0;
  overflow-wrap: anywhere;
}
.rme-name {
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  color: var(--text-primary);
}
.rme-moves,
.rme-counts {
  grid-column: 2;
}
.rme-moves {
  font-variant-numeric: tabular-nums;
}
.rme-moves--down {
  color: var(--color-warning);
}
.rme-counts {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-3);
}
.rme-count--taken {
  color: var(--color-error);
}
.rme-count--given {
  color: var(--color-success);
}
.rme-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  padding: var(--space-1) var(--space-1) var(--space-4) var(--space-6);
}
.rme-label {
  margin: 0 0 var(--space-1);
  font-size: var(--text-xs);
  font-weight: var(--font-bold);
  color: var(--text-muted);
}
.rme-hint {
  margin-bottom: var(--space-2);
}
.rme-rows {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr));
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}
@media (min-width: 1024px) {
  .rme-head {
    grid-template-columns: auto minmax(160px, 1fr) 150px 200px minmax(0, 2fr);
  }
  .rme-moves,
  .rme-counts {
    grid-column: auto;
  }
}
@media (prefers-reduced-motion: reduce) {
  .rme-chevron {
    transition: none;
  }
}
</style>
