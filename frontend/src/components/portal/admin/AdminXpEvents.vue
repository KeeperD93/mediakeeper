<template>
  <div>
    <div class="pt-xp-header">
      <p class="pt-xp-hint">{{ $t('portal.admin.xpEvents.hint') }}</p>
      <button type="button" class="pt-btn pt-btn--primary mk-touch-mobile" @click="openCreate">
        + {{ $t('portal.admin.xpEvents.create') }}
      </button>
    </div>

    <div class="pt-admin-table">
      <XpEventRow
        v-for="ev in events"
        :key="ev.id"
        :ev="ev"
        :format-date="formatDate"
        :library-names="libraryNames"
        @edit="openEdit"
        @remove="remove"
      />
      <div v-if="!events.length" class="pt-empty">
        {{ loadFailed ? $t('common.apiError.loadFailed') : $t('portal.admin.xpEvents.empty') }}
      </div>
    </div>

    <XpEventForm
      v-if="showForm"
      v-model:selected-actions="selectedActions"
      v-model:selected-libraries="selectedLibraries"
      :form="form"
      :libraries="libraries"
      :can-save="canSave"
      :is-edit="!!editingId"
      :busy="saving"
      @close="showForm = false"
      @submit="submit"
    />
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { resolveApiError, resolveScopedError } from '@/composables/useApi'
import { useXpEvents } from '@/composables/portal/useXpEvents'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { useI18n } from 'vue-i18n'
import { useConfirm } from '@/composables/useConfirm'
import XpEventRow from './AdminXpEvents/XpEventRow.vue'
import XpEventForm from './AdminXpEvents/XpEventForm.vue'
import { localizedDateTime } from '@/utils/datetime'
import { actionsOfXpEvent } from '@/utils/portal/xpEventActions'

const mkConfirm = useConfirm()

const { events, libraries, fetchEvents, fetchLibraries, saveEvent, deleteEvent } = useXpEvents()
const { showToast } = useToast()
const { t } = useI18n()

const loadFailed = ref(false)
const showForm = ref(false)
const saving = ref(false)
const editingId = ref(null)
const selectedActions = ref([])
const selectedLibraries = ref([])
const form = reactive({
  name: '',
  description: '',
  multiplier: 2.0,
  starts_at: '',
  ends_at: '',
  enabled: true,
})

const canSave = computed(
  () => form.name.trim() && form.starts_at && form.ends_at && form.multiplier > 0,
)

// The name of each known library, for the rows: a library dropped from the media
// server is named by the rows themselves.
const libraryNames = computed(() => Object.fromEntries(libraries.value.map(l => [l.id, l.name])))

function formatDate(s) {
  if (!s) return '—'
  return localizedDateTime(new Date(s), { dateStyle: 'short', timeStyle: 'short' })
}

function reset() {
  form.name = ''
  form.description = ''
  form.multiplier = 2.0
  form.starts_at = ''
  form.ends_at = ''
  form.enabled = true
  selectedActions.value = []
  selectedLibraries.value = []
  editingId.value = null
}

function openCreate() {
  reset()
  // Default: tomorrow → 1 week later
  const now = new Date()
  const start = new Date(now.getTime() + 24 * 3600 * 1000)
  const end = new Date(start.getTime() + 7 * 24 * 3600 * 1000)
  form.starts_at = toLocalISO(start)
  form.ends_at = toLocalISO(end)
  showForm.value = true
}

function openEdit(ev) {
  editingId.value = ev.id
  form.name = ev.name
  form.description = ev.description || ''
  form.multiplier = ev.multiplier
  form.starts_at = toLocalISO(new Date(ev.starts_at))
  form.ends_at = toLocalISO(new Date(ev.ends_at))
  selectedActions.value = actionsOfXpEvent(ev)
  selectedLibraries.value = [...(ev.title_criteria?.libraries || [])]
  form.enabled = ev.enabled
  showForm.value = true
}

function toLocalISO(d) {
  const tz = d.getTimezoneOffset() * 60000
  return new Date(d - tz).toISOString().slice(0, 16)
}

// The list on screen survives a failed reload: only the message says it may be behind.
async function load(...fetches) {
  loadFailed.value = false
  try {
    await Promise.all(fetches.map(fetchList => fetchList()))
  } catch (e) {
    console.error('[AdminXpEvents.load]', e)
    loadFailed.value = true
    showToast(resolveApiError(e.message, 'common.apiError.loadFailed'), TOAST_TYPE.ERR)
  }
}

async function submit() {
  const payload = {
    name: form.name.trim(),
    description: form.description.trim() || null,
    multiplier: form.multiplier,
    starts_at: new Date(form.starts_at).toISOString(),
    ends_at: new Date(form.ends_at).toISOString(),
    action_filter: selectedActions.value.length ? selectedActions.value.join(',') : null,
    title_criteria: { libraries: selectedLibraries.value },
    enabled: form.enabled,
  }
  saving.value = true
  try {
    await saveEvent(editingId.value, payload)
  } catch (e) {
    console.error('[AdminXpEvents.submit]', e)
    showToast(
      resolveScopedError('portal.admin.xpEvents.errors', e.message, 'common.apiError.saveFailed'),
      TOAST_TYPE.ERR,
    )
    return
  } finally {
    saving.value = false
  }
  showToast(t('common.saved'), TOAST_TYPE.OK)
  showForm.value = false
  await load(fetchEvents)
}

async function remove(id) {
  const ok = await mkConfirm({
    title: t('common.confirmTitle.delete'),
    message: t('portal.admin.xpEvents.confirmDelete'),
    variant: 'danger',
    confirmLabel: t('common.delete'),
  })
  if (!ok) return
  try {
    await deleteEvent(id)
  } catch (e) {
    console.error('[AdminXpEvents.remove]', e)
    showToast(resolveApiError(e.message, 'common.apiError.deleteFailed'), TOAST_TYPE.ERR)
    return
  }
  showToast(t('common.success'), TOAST_TYPE.OK)
  await load(fetchEvents)
}

onMounted(() => load(fetchEvents, fetchLibraries))
</script>

<style scoped>
.pt-xp-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  margin-bottom: 1rem;
  flex-wrap: wrap;
}
.pt-xp-hint {
  font-size: var(--text-sm);
  color: var(--text-muted);
  margin: 0;
  flex: 1;
  min-width: 200px;
}
.pt-btn {
  padding: 0.45rem 1rem;
  border-radius: var(--radius-btn);
  border: 1px solid var(--border);
  background: var(--bg-tertiary);
  color: var(--text-primary);
  font-weight: var(--font-medium);
  cursor: pointer;
  font-size: var(--text-sm);
}
.pt-btn--primary {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--text-primary);
}
.pt-empty {
  color: var(--text-muted);
  text-align: center;
  padding: 2rem 0;
  font-style: italic;
}
</style>
