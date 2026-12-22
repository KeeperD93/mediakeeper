/**
 * What a member is told about: the situations the server lists for them, by family, each
 * with their choice. Read by the settings and by the first-login wizard, where a change
 * is saved as soon as it is made.
 */
import { ref } from 'vue'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

const SETTINGS_URL = '/api/portal/notification-settings'

// Settled once no choice is on its way any more, from whichever list it was made: the
// step or the tab may be left and come back to before the server has it.
let lastSave = Promise.resolve()

export function useNotificationChoices() {
  const { apiGet, apiPatch } = useApi()
  const { showToast } = useToast()
  const families = ref([])
  const loading = ref(false)
  const failed = ref(false)

  // By situation: what the server holds, and what it has not been told yet.
  const held = {}
  let waiting = {}
  let saving = false

  const lines = () => families.value.flatMap(family => family.situations)

  async function load() {
    loading.value = true
    failed.value = false
    try {
      await lastSave
      families.value = (await apiGet(SETTINGS_URL)).families
      for (const line of lines()) held[line.kind] = line.enabled
    } catch (err) {
      console.error('[useNotificationChoices.load]', err)
      failed.value = true
    } finally {
      loading.value = false
    }
  }

  async function send(sent) {
    try {
      await apiPatch(SETTINGS_URL, { situations: sent })
      Object.assign(held, sent)
    } catch (err) {
      const changes = Object.entries(sent)
      // One line that is no longer theirs has the whole request refused: each on its own,
      // the others are saved.
      if (err.message === 'invalid_situation' && changes.length > 1) {
        for (const [kind, enabled] of changes) await send({ [kind]: enabled })
        return
      }
      console.error('[useNotificationChoices.send]', err)
      for (const line of lines()) {
        // Changed again meanwhile, it has another try coming.
        if (line.kind in sent && !(line.kind in waiting)) line.enabled = held[line.kind]
      }
      showToast(
        resolveApiError(err.message, 'portal.notificationChoices.saveFailed'),
        TOAST_TYPE.ERR,
      )
    }
  }

  // One request at a time, with whatever changed during the one before: two at once could
  // land in the wrong order, and a quick hand would soon meet the rate limit.
  async function save() {
    saving = true
    while (Object.keys(waiting).length) {
      const sent = waiting
      waiting = {}
      await send(sent)
    }
    saving = false
  }

  function choose(line, enabled) {
    line.enabled = enabled
    waiting[line.kind] = enabled
    if (!saving) lastSave = save()
  }

  return { families, loading, failed, load, choose }
}
