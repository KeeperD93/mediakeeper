<template>
  <div v-if="refusal || said" class="rou">
    <p v-if="refusal" class="rou-refused" role="alert">{{ errorText(refusal) }}</p>
    <ul v-else class="pt-debug-recheck-summary pt-debug-facts" :class="{ 'rou-failed': isFailed }">
      <li v-for="line in said" :key="line">{{ line }}</li>
      <li v-if="next" class="rou-next">
        {{ $t(`portal.admin.debug.recalc.${next}`) }}
        <router-link v-if="next === 'next'" class="rou-link" to="/admin/portal?tab=news">
          {{ $t('portal.admin.debug.recalc.nextNews') }}
        </router-link>
        <router-link class="rou-link" to="/admin/portal?tab=settings">
          {{ $t('portal.admin.debug.recalc.nextPortal') }}
        </router-link>
      </li>
    </ul>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveScopedError } from '@/composables/useApi'
import { RECALC_STATE, RECALC_WORK } from '@/constants/fullRecalc'
import { localizedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  /** The last work, over by now; null when none was begun since the server started. */
  job: { type: Object, default: null },
  /** Why what was just asked for did not start, by its code. */
  refusal: { type: String, default: '' },
})

const { t } = useI18n()
const text = (key, ...named) => t(`portal.admin.debug.recalc.${key}`, ...named)
const errorText = code =>
  resolveScopedError('portal.admin.debug.recalc.errors', code, 'portal.admin.debug.errorGeneric')

const isFailed = computed(() => props.job?.state !== RECALC_STATE.DONE)
// Nobody is told by itself, and the portal stays closed until somebody opens it.
const next = computed(() => {
  if (isFailed.value || props.job.work !== RECALC_WORK.APPLY || props.job.result.broken) return ''
  return props.job.result.players ? 'next' : 'nextNothing'
})

/** With the count, only when there is something to count. */
const some = (key, count) => (count ? [text(key, { n: localizedNumber(count) }, count)] : [])

function applied(result) {
  const movedNobody = result.broken || result.gone ? 'appliedToNobody' : 'appliedNothing'
  return [
    ...(result.players
      ? [
          text('appliedTo', { n: localizedNumber(result.players) }, result.players),
          text('trophiesMoved', {
            given: localizedNumber(result.given),
            taken: localizedNumber(result.taken),
            redated: localizedNumber(result.redated),
          }),
        ]
      : [text(movedNobody)]),
    ...some('spared', result.spared),
    ...some('gone', result.gone),
    ...some('broken', result.broken),
    ...(result.backup ? [text('backup', { name: result.backup })] : []),
  ]
}

function undone(result) {
  return [
    text('undone', { n: localizedNumber(result.players) }, result.players),
    ...some('gone', result.gone),
    ...(result.left || result.xp_left
      ? [
          text('leftAsTheyAre', {
            trophies: localizedNumber(result.left),
            xp: localizedNumber(result.xp_left),
          }),
        ]
      : []),
    text('undoReopened'),
  ]
}

const said = computed(() => {
  if (!props.job) return null
  const { work, state, error, result, is_written: isWritten } = props.job
  if (state === RECALC_STATE.INTERRUPTED) {
    return [text(`cut.${work}${isWritten ? 'Written' : ''}`)]
  }
  if (state === RECALC_STATE.FAILED) {
    return [
      errorText(error),
      // Told for what the database did not confirm alone.
      ...(isWritten === undefined ? [] : [text(isWritten ? 'isWritten' : 'isNotWritten')]),
    ]
  }
  if (work === RECALC_WORK.SIMULATE) return [text('simulated')]
  return work === RECALC_WORK.APPLY ? applied(result) : undone(result)
})
</script>

<style scoped>
.rou-refused {
  margin: 0;
  font-size: var(--text-sm);
  color: var(--color-error);
}
.rou-failed {
  border-left-color: var(--color-error);
}
.rou-next {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-3);
  align-items: center;
}
.rou-link {
  display: inline-flex;
  align-items: center;
  min-height: var(--touch-target);
  color: var(--accent-200);
  text-decoration: underline;
}
.rou-link:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
@media (min-width: 768px) {
  .rou-link {
    min-height: 0;
  }
}
</style>
