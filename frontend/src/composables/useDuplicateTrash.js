import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveApiError, resolveScopedError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { ALREADY_DONE, TRASH_SETTINGS_CHANGED, TRASH_STATE } from '@/constants/duplicateTrash'
import { TOAST_TYPE } from '@/constants/toast'
import { formatBytes } from '@/utils/bytes'

const TRASH_URL = '/api/duplicates/trash'
// Files per request, so that each one is answered before a proxy gives up on it.
const CHUNK = 20

/** The trash of the Duplicates page. ``afterGesture``: reads again what a gesture changed beside it. */
export function useDuplicateTrash({ afterGesture }) {
  const { t } = useI18n()
  const { apiGet, apiPost, apiPut } = useApi()
  const { showToast } = useToast()
  const mkConfirm = useConfirm()

  const trashItems = ref([])
  const trashSilent = ref([])
  const trashTask = ref(null)
  // null until answered: a trash that was not read is no empty one.
  const trashRead = ref(null)
  // null until read: no question may promise anything before.
  const trashSettings = ref(null)
  const trashBusy = ref(false)
  const trashBytes = computed(() => trashItems.value.reduce((sum, entry) => sum + entry.size, 0))

  // Resolves to what the server holds now, ``null`` when it does not say.
  async function loadTrashSettings() {
    try {
      trashSettings.value = await apiGet(`${TRASH_URL}/settings`)
      return trashSettings.value
    } catch (e) {
      console.error('[useDuplicateTrash.loadTrashSettings]', e)
      return null
    }
  }

  // It waits for every disk, and a file may go or come back meanwhile: only the last one asked counts.
  let lastAsked = 0
  async function loadTrash() {
    const asked = ++lastAsked
    try {
      const [told, settings] = await Promise.all([
        apiGet(TRASH_URL),
        trashSettings.value ?? loadTrashSettings(),
      ])
      if (asked !== lastAsked) return
      trashItems.value = told.items
      trashSilent.value = told.silent
      trashTask.value = told.task
      trashRead.value = !!settings
    } catch (e) {
      if (asked !== lastAsked) return
      console.error('[useDuplicateTrash.loadTrash]', e)
      trashRead.value = false
    }
  }

  // The files that would go at the next passage, kept until then by the longer delay.
  const goneSooner = days =>
    trashItems.value.filter(
      ({ state, replaced, left }) =>
        state === TRASH_STATE.HERE && replaced && left && trashSettings.value.days - left >= days,
    ).length

  async function saveTrashSettings({ on, days }) {
    const replaces = trashSettings.value
    const count = goneSooner(days)
    const agreed =
      !count ||
      (await mkConfirm({
        title: t('common.confirmTitle.action'),
        message: t('duplicates.trash.daysShorter', { count }, count),
        variant: 'warn',
      }))
    // A copy: what was typed gives way to what is held, even when nothing changed.
    trashSettings.value = { ...replaces }
    if (!agreed) return
    try {
      trashSettings.value = await apiPut(`${TRASH_URL}/settings`, { on, days, replaces })
      showToast(t('duplicates.trash.saved'), TOAST_TYPE.OK)
    } catch (e) {
      console.error('[useDuplicateTrash.saveTrashSettings]', e)
      showToast(
        resolveScopedError('duplicates.errors', e.message, 'duplicates.trash.notSaved'),
        TOAST_TYPE.ERR,
      )
      if (e.message !== TRASH_SETTINGS_CHANGED) return
      await loadTrashSettings()
    }
    await loadTrash()
  }

  /** Ask for a gesture on these entries. Resolves to the results that succeeded. */
  async function ask(gesture, entries) {
    const done = []
    const failures = new Map()
    trashBusy.value = true
    for (let i = 0; i < entries.length; i += CHUNK) {
      const ids = entries.slice(i, i + CHUNK).map(({ id }) => id)
      try {
        const { results } = await apiPost(`${TRASH_URL}/${gesture}`, { ids })
        for (const { error } of results)
          if (error) failures.set(error, (failures.get(error) || 0) + 1)
        done.push(...results.filter(({ error }) => !error))
        const gone = new Set(ids.filter((_, n) => !results[n].error))
        trashItems.value = trashItems.value.filter(({ id }) => !gone.has(id))
      } catch (e) {
        console.error('[useDuplicateTrash.ask]', e)
        // The server may have done some, and go on: only the list can tell.
        showToast(resolveApiError(e.message, 'duplicates.trash.noAnswer'), TOAST_TYPE.WARN)
        break
      }
    }
    trashBusy.value = false
    // Not waited for: a disk that does not answer would hold back what is said of this one.
    loadTrash()
    afterGesture()
    for (const [code, count] of failures) {
      if (code === ALREADY_DONE) {
        showToast(t('duplicates.trash.alreadyGone', { count }, count), TOAST_TYPE.WARN)
        continue
      }
      const reason = resolveScopedError('duplicates.errors', code, 'duplicates.errors.failed')
      showToast(t('duplicates.trash.notDone', { count, reason }, count), TOAST_TYPE.ERR)
    }
    return done
  }

  async function restoreFromTrash(entry) {
    const [done] = await ask('restore', [entry])
    if (!done) return
    const key = done.name === entry.name ? 'restored' : 'restoredAs'
    showToast(t(`duplicates.trash.${key}`, { name: done.name }), TOAST_TYPE.OK)
  }

  // The daily task never lets these go: only a person decides, and has to know it.
  function lastCopies(entries) {
    const count = entries.filter(
      ({ state, replaced }) => !replaced && state !== TRASH_STATE.MISSING,
    ).length
    if (!count) return ''
    if (entries.length === 1) return ` ${t('duplicates.trash.lastCopy')}`
    return ` ${t('duplicates.trash.lastCopies', { count }, count)}`
  }

  async function erase(entries, message) {
    const confirmed = await mkConfirm({
      title: t('common.confirmTitle.delete'),
      message: message + lastCopies(entries),
      items: entries.map(({ title, name }) => [title, name].filter(Boolean).join(' · ')),
      variant: 'danger',
      confirmLabel: t('common.delete'),
    })
    if (!confirmed) return
    const { length } = await ask('delete', entries)
    if (length) showToast(t('duplicates.trash.deleted', { n: length }, length), TOAST_TYPE.OK)
  }
  const deleteFromTrash = entry => erase([entry], t('duplicates.trash.deleteOne'))
  // Those on screen, and no file put there since.
  function emptyTrash() {
    const entries = trashItems.value
    const count = entries.length
    const size = formatBytes(trashBytes.value)
    return erase(entries, t('duplicates.trash.deleteAll', { count, size }, count))
  }

  return {
    trashItems,
    trashSilent,
    trashTask,
    trashRead,
    trashSettings,
    trashBusy,
    trashBytes,
    loadTrash,
    loadTrashSettings,
    saveTrashSettings,
    restoreFromTrash,
    deleteFromTrash,
    emptyTrash,
  }
}
