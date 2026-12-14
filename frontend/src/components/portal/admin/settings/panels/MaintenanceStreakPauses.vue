<template>
  <div class="set-pause">
    <h4 class="set-pause-title">{{ $t('portal.admin.settings.streakPauses.title') }}</h4>
    <p class="set-pause-hint">{{ $t('portal.admin.settings.streakPauses.hint') }}</p>

    <form class="set-pause-form" @submit.prevent="add">
      <div class="set-pause-field">
        <label class="set-pause-label" :for="startId">
          {{ $t('portal.admin.settings.streakPauses.from') }}
        </label>
        <input :id="startId" v-model="start" type="date" class="set-pause-date mk-touch-mobile" />
      </div>
      <div class="set-pause-field">
        <label class="set-pause-label" :for="endId">
          {{ $t('portal.admin.settings.streakPauses.to') }}
        </label>
        <input :id="endId" v-model="end" type="date" class="set-pause-date mk-touch-mobile" />
      </div>
      <button
        type="submit"
        class="set-bar-btn set-bar-btn--primary mk-touch-mobile"
        :disabled="busy || !start || !end"
      >
        {{ $t('common.add') }}
      </button>
    </form>

    <p v-if="!pauses.length" class="set-pause-empty">
      {{ $t('portal.admin.settings.streakPauses.empty') }}
    </p>
    <ul v-else class="set-pause-list">
      <li v-for="period in pauses" :key="period.start" class="set-pause-item">
        <span class="set-pause-span">{{ spanLabel(period) }}</span>
        <span class="set-pause-origin">{{ originLabel(period) }}</span>
        <button
          type="button"
          class="set-pause-del mk-touch-mobile"
          :disabled="busy"
          :aria-label="$t('portal.admin.settings.streakPauses.remove')"
          @click="remove(period)"
        >
          <Trash2 :size="16" />
        </button>
      </li>
    </ul>
  </div>
</template>

<script setup>
import { onMounted, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { Trash2 } from 'lucide-vue-next'
import { resolveScopedError } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { useStreakPauses } from '@/composables/portal/useStreakPauses'
import { PAUSE_ORIGIN } from '@/constants/streakPauses'
import { TOAST_TYPE } from '@/constants/toast'
import { localizedDate } from '@/utils/datetime'

const ERROR_SCOPE = 'portal.admin.settings.streakPauses.errors'
const DAY_FORMAT = { day: 'numeric', month: 'long', year: 'numeric' }

const { t } = useI18n()
const { showToast } = useToast()
const mkConfirm = useConfirm()
const api = useStreakPauses()
const startId = useId()
const endId = useId()

const pauses = ref([])
const start = ref('')
const end = ref('')
const busy = ref(false)

function dayLabel(iso) {
  // A bare ISO day reads as UTC midnight, which names the day before west of Greenwich.
  return localizedDate(new Date(`${iso}T00:00:00`), DAY_FORMAT)
}

function spanLabel(period) {
  const first = dayLabel(period.start)
  return period.start === period.end
    ? t('portal.admin.settings.streakPauses.single', { day: first })
    : t('portal.admin.settings.streakPauses.range', { start: first, end: dayLabel(period.end) })
}

function originLabel(period) {
  return period.origin === PAUSE_ORIGIN.MANUAL
    ? t('portal.admin.settings.streakPauses.originManual')
    : t('portal.admin.settings.streakPauses.originAuto')
}

/** Run a call that answers the periods left. Returns false once its error is shown. */
async function run(call) {
  busy.value = true
  try {
    pauses.value = await call()
    return true
  } catch (err) {
    console.error('[MaintenanceStreakPauses]', err)
    showToast(resolveScopedError(ERROR_SCOPE, err?.message, 'common.error'), TOAST_TYPE.ERR)
    return false
  } finally {
    busy.value = false
  }
}

async function add() {
  if (!start.value || !end.value) return
  if (!(await run(() => api.addPause(start.value, end.value)))) return
  start.value = ''
  end.value = ''
  showToast(t('common.saved'), TOAST_TYPE.OK)
}

async function remove(period) {
  const ok = await mkConfirm({
    title: t('common.confirmTitle.remove'),
    message: t('portal.admin.settings.streakPauses.confirmRemove', { span: spanLabel(period) }),
    variant: 'danger',
    confirmLabel: t('common.delete'),
    cancelLabel: t('common.cancel'),
  })
  if (!ok) return
  if (await run(() => api.removePause(period.start))) showToast(t('common.saved'), TOAST_TYPE.OK)
}

onMounted(() => run(api.listPauses))
</script>

<style scoped>
.set-pause {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-3-5) var(--space-5);
  border-top: var(--border-width) solid var(--border);
}
.set-pause-title {
  margin: 0;
  font-size: var(--text-base);
  font-weight: var(--font-medium);
  color: var(--text-primary);
}
.set-pause-hint {
  margin: 0;
  font-size: var(--text-xs);
  line-height: var(--lh-snug);
  color: var(--text-muted);
}
.set-pause-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-2-5);
}
.set-pause-field {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}
.set-pause-label {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.set-pause-date {
  width: 100%;
  background: var(--bg-primary);
  border: var(--border-width) solid var(--border);
  border-radius: var(--radius-input);
  padding: var(--space-2) var(--space-2-5);
  font: inherit;
  font-size: var(--text-sm);
  color: var(--text-primary);
  /* The native day picker follows the dark theme instead of the system one. */
  color-scheme: dark;
}
.set-pause-date:focus-visible,
.set-pause-del:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
.set-pause-empty {
  margin: 0;
  font-size: var(--text-sm);
  color: var(--text-faint);
}
.set-pause-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  margin: 0;
  padding: 0;
  list-style: none;
}
.set-pause-item {
  display: flex;
  align-items: center;
  gap: var(--space-2-5);
  padding: var(--space-1) var(--space-2-5);
  background: var(--surface-1);
  border: var(--border-width) solid var(--border-subtle);
  border-radius: var(--radius-input);
  font-size: var(--text-sm);
}
.set-pause-span {
  flex: 1;
  min-width: 0;
  color: var(--text-primary);
}
.set-pause-origin {
  flex-shrink: 0;
  padding: var(--space-half) var(--space-2);
  background: var(--surface-3);
  border-radius: var(--radius-sm);
  font-size: var(--text-2xs);
  color: var(--text-muted);
}
.set-pause-del {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-1);
  border: none;
  border-radius: var(--radius-sm);
  background: none;
  color: var(--text-muted);
  cursor: pointer;
}
.set-pause-del:disabled {
  opacity: var(--opacity-disabled);
  cursor: not-allowed;
}
@media (hover: hover) {
  .set-pause-del:hover:not(:disabled) {
    color: var(--color-error);
  }
}
@media (min-width: 480px) {
  .set-pause-form {
    flex-flow: row wrap;
    align-items: flex-end;
  }
  .set-pause-field {
    flex: 1 1 150px;
    min-width: 0;
  }
}
</style>
