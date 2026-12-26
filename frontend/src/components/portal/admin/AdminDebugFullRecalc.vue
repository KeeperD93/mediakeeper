<template>
  <section ref="cardRef" class="pt-debug-card" tabindex="-1">
    <h3 class="pt-debug-title">{{ $t('portal.admin.debug.recalc.title') }}</h3>
    <p class="pt-debug-sub">{{ $t('portal.admin.debug.recalc.hint') }}</p>

    <DebugLoadFailed v-if="!status && isLost" @retry="load" />
    <p v-else-if="!status" class="pt-debug-sub">{{ $t('common.loading') }}</p>
    <template v-else>
      <p :class="isAwaited ? 'pt-debug-warn' : 'pt-debug-sub'">{{ standing }}</p>

      <RecalcReadiness v-if="readiness && !isRunning" :readiness="readiness" @changed="load" />

      <RecalcActions
        :status="status"
        :readiness="readiness"
        :simulation="simulation"
        :busy="isRunning || isAsking"
        @simulate="run(simulate)"
        @apply="confirmApply"
        @undo="confirmUndo"
      />

      <div aria-live="polite">
        <RecalcProgress v-if="isRunning" :job="job" :is-lost="isLost" />
        <RecalcOutcome v-else :job="job" :refusal="refusal" />
      </div>

      <template v-if="simulation && !isRunning && trophies.length">
        <RecalcSummary :simulation="simulation" :trophies="trophies" />
        <p v-if="kept.size" class="pt-debug-recheck-summary" role="status">{{ keptNote }}</p>
        <RecalcMembers
          :rows="simulation.rows"
          :trophies="trophies"
          :revealed="revealed"
          :is-kept="isKept"
          @reveal="id => $emit('reveal', id)"
          @keep="keep"
        />
      </template>
    </template>
  </section>
</template>

<script setup>
import { computed, nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import DebugLoadFailed from '@/components/portal/admin/debug/DebugLoadFailed.vue'
import RecalcActions from '@/components/portal/admin/debug/RecalcActions.vue'
import RecalcMembers from '@/components/portal/admin/debug/RecalcMembers.vue'
import RecalcOutcome from '@/components/portal/admin/debug/RecalcOutcome.vue'
import RecalcProgress from '@/components/portal/admin/debug/RecalcProgress.vue'
import RecalcReadiness from '@/components/portal/admin/debug/RecalcReadiness.vue'
import RecalcSummary from '@/components/portal/admin/debug/RecalcSummary.vue'
import { useFullRecalc } from '@/composables/portal/useFullRecalc'
import { useRecalcAwaited } from '@/composables/portal/useRecalcAwaited'
import { useConfirm } from '@/composables/useConfirm'
import { localizedDateTime } from '@/utils/datetime'
import { isFocusLost } from '@/utils/lostFocus'
import { localizedNumber } from '@/utils/localizedNumber'

defineProps({
  /** The whole catalogue, for their names and how each is earned. */
  trophies: { type: Array, required: true },
  /** The secret trophies the administrator asked to reveal, by id. */
  revealed: { type: Set, required: true },
})
// `changed`: the trophies and the XP of the members may have moved.
const emit = defineEmits(['changed', 'reveal'])

const { t } = useI18n()
const mkConfirm = useConfirm()
const { isAwaited } = useRecalcAwaited()
const text = (key, ...named) => t(`portal.admin.debug.recalc.${key}`, ...named)

const {
  status,
  job,
  isRunning,
  isLost,
  isAsking,
  refusal,
  readiness,
  simulation,
  kept,
  isKept,
  keep,
  load,
  simulate,
  apply,
  undo,
} = useFullRecalc(() => emit('changed'))

const standing = computed(() => {
  const { awaited_since: awaited, imported_since: imported, undoable } = status.value
  if (awaited) return text(undoable ? 'awaitedAgain' : 'awaited')
  if (imported) return text('awaitedImport')
  if (!undoable) return text('notAwaited')
  return text('applied', {
    date: localizedDateTime(undoable.as_of, { dateStyle: 'long', timeStyle: 'short' }),
  })
})

const keptNote = computed(() => text('keptNote', { n: localizedNumber(kept.value.size) }))

const cardRef = ref(null)
// The button pressed goes off, and the focus with it: the card keeps the place of the keyboard.
async function run(work) {
  const isOver = work()
  await nextTick()
  if (isFocusLost()) cardRef.value.focus({ preventScroll: true })
  await isOver
}

async function confirmApply() {
  const { players_changed: players, given, taken, redated } = simulation.value
  const ok = await mkConfirm({
    title: text('confirmApply'),
    message: players
      ? text('confirmPlayers', { n: localizedNumber(players) }, players)
      : text('confirmNobody'),
    items: [
      text('trophiesMoved', {
        given: localizedNumber(given),
        taken: localizedNumber(taken),
        redated: localizedNumber(redated),
      }),
      ...(kept.value.size ? [keptNote.value] : []),
      text('confirmBackup'),
      text('confirmSilence'),
      text('confirmUndoable'),
    ],
    variant: 'danger',
    confirmLabel: t('common.apply'),
  })
  if (ok) await run(apply)
}

async function confirmUndo() {
  const ok = await mkConfirm({
    title: text('confirmUndo'),
    message: text('undoHint'),
    items: [text('undoReopened')],
    variant: 'danger',
    confirmLabel: text('undo'),
    // « Cancel », next to « Cancel the recalculation », would say either.
    cancelLabel: t('common.close'),
  })
  if (ok) await run(undo)
}
</script>

<!-- Styles live in assets/styles/portal/admin-debug.css, under the .pt-debug root of the page. -->
