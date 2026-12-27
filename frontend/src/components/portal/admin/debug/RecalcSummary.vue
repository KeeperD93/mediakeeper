<template>
  <div class="rsu">
    <h4 class="rsu-title">{{ $t('portal.admin.debug.recalc.resultTitle') }}</h4>
    <p class="pt-debug-sub">
      {{
        $t('portal.admin.debug.recalc.madeAt', {
          date: localizedDateTime(simulation.as_of, { dateStyle: 'long', timeStyle: 'short' }),
        })
      }}
    </p>
    <p v-if="!simulation.players_changed" class="pt-debug-recheck-summary">
      {{ $t('portal.admin.debug.recalc.nothing') }}
    </p>

    <dl class="rsu-facts">
      <div v-for="fact in facts" :key="fact.id">
        <dt>{{ $t(`portal.admin.debug.recalc.fact.${fact.id}`) }}</dt>
        <dd>{{ fact.value }}</dd>
      </div>
    </dl>

    <p v-if="simulation.broken.length" class="pt-debug-warn">
      {{ $t('portal.admin.debug.recalc.brokenNow', { names: brokenNames }) }}
    </p>
    <p v-if="taken.some(one => one.isMost)" class="pt-debug-warn">
      {{ $t('portal.admin.debug.recalc.lookFirst') }}
    </p>

    <details v-for="list in lists" :key="list.id" class="rsu-list" :data-list="list.id">
      <summary class="rsu-summary">{{ list.title }}</summary>
      <p v-if="list.hint" class="pt-debug-sub">{{ list.hint }}</p>
      <ul class="rsu-rows">
        <li v-for="row in list.rows" :key="row.id" class="rsu-row">
          <span class="rsu-what">
            {{ row.text }}
            <span v-if="row.tier" class="pt-debug-ach-tag">{{ row.tier }}</span>
          </span>
          <span class="rsu-count" :class="{ 'pt-debug-warn': row.isMost }">{{ row.count }}</span>
        </li>
      </ul>
    </details>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRecalcWording } from '@/composables/portal/useRecalcWording'
import { tierText } from '@/composables/portal/useTrophyCatalogue'
import { localizedDateTime } from '@/utils/datetime'
import { localizedNumber, signedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  /** What the server found, member by member, and all of it added up. */
  simulation: { type: Object, required: true },
  trophies: { type: Array, required: true },
})

const { t } = useI18n()
const text = (key, named) => t(`portal.admin.debug.recalc.${key}`, named)
const { trophyOf, keptText } = useRecalcWording(() => props.trophies)

const facts = computed(() => {
  const found = props.simulation
  const move = (from, to) =>
    text('fromTo', { from: localizedNumber(from), to: localizedNumber(to) })
  return [
    {
      id: 'members',
      value: text('outOf', {
        n: localizedNumber(found.players_changed),
        m: localizedNumber(found.players),
      }),
    },
    { id: 'given', value: signedNumber(found.given) },
    { id: 'taken', value: signedNumber(-found.taken) },
    { id: 'redated', value: localizedNumber(found.redated) },
    { id: 'kept', value: localizedNumber(found.kept) },
    { id: 'notReviewed', value: localizedNumber(found.not_reviewed) },
    {
      id: 'levels',
      value: text('upAndDown', {
        up: localizedNumber(found.levels_up),
        down: localizedNumber(found.levels_down),
      }),
    },
    { id: 'xp', value: move(found.xp_before, found.xp_after) },
  ]
})

const brokenNames = computed(() =>
  props.simulation.broken.map(one => one.display_name ?? `#${one.user_id}`).join(', '),
)

const named = id => ({ id, text: t(trophyOf(id).name_key), tier: tierText(t, trophyOf(id)) })

/** How many times each comes, the most frequent first. */
function counted(all) {
  const counts = new Map()
  for (const one of all) counts.set(one, (counts.get(one) ?? 0) + 1)
  return [...counts].sort(([, a], [, b]) => b - a)
}

// Those taken from more than half of who holds them come first: a rule that would do so by mistake shows here.
const taken = computed(() =>
  props.simulation.taken_from
    .map(({ achievement_id: id, members, holders }) => ({
      ...named(id),
      isMost: members * 2 > holders,
      count: text('outOf', { n: localizedNumber(members), m: localizedNumber(holders) }),
    }))
    .sort((a, b) => b.isMost - a.isMost),
)
const kept = computed(() =>
  counted(props.simulation.rows.flatMap(row => row.kept.map(one => one.reason))).map(
    ([reason, count]) => ({ id: reason, text: keptText(reason), count: localizedNumber(count) }),
  ),
)
const notReviewed = computed(() =>
  counted(props.simulation.rows.flatMap(row => row.not_reviewed)).map(([id, count]) => ({
    ...named(id),
    count: localizedNumber(count),
  })),
)
const lists = computed(() =>
  [
    { id: 'taken', title: text('takenList'), hint: text('takenListHint'), rows: taken.value },
    { id: 'kept', title: text('keptList'), hint: text('keptListHint'), rows: kept.value },
    {
      id: 'notReviewed',
      title: text('notReviewedList'),
      hint: text('notReviewedHint'),
      rows: notReviewed.value,
    },
  ].filter(list => list.rows.length),
)
</script>

<style scoped>
.rsu {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding-top: var(--space-3);
  border-top: var(--border-width-thin) solid var(--border);
}
.rsu-title {
  margin: 0;
  font-size: var(--text-base);
  font-weight: var(--font-bold);
  color: var(--text-primary);
}
.rsu-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: var(--space-2);
  margin: 0;
}
.rsu-facts > div {
  padding: var(--space-2) var(--space-3);
  background: var(--bg-tertiary);
  border-radius: var(--radius-sm);
}
.rsu-facts dt {
  font-size: var(--text-2xs);
  color: var(--text-muted);
}
.rsu-facts dd {
  margin: 0;
  font-size: var(--text-base);
  font-weight: var(--font-bold);
  font-variant-numeric: tabular-nums;
  color: var(--text-primary);
}
.rsu-summary {
  min-height: var(--touch-target);
  align-content: center;
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  color: var(--text-primary);
  cursor: pointer;
}
.rsu-summary:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
.rsu-rows {
  max-width: var(--container-narrow);
  margin: var(--space-2) 0 0;
  padding: 0;
  list-style: none;
}
.rsu-row {
  display: flex;
  gap: var(--space-3);
  align-items: baseline;
  justify-content: space-between;
  padding-block: var(--space-1);
  font-size: var(--text-xs);
}
.rsu-row + .rsu-row {
  border-top: var(--border-width-thin) solid var(--border-default);
}
.rsu-what {
  min-width: 0;
  line-height: var(--lh-normal);
  color: var(--text-primary);
}
.rsu-count {
  flex-shrink: 0;
  font-variant-numeric: tabular-nums;
}
@media (min-width: 768px) {
  .rsu-summary {
    min-height: 0;
  }
}
</style>
