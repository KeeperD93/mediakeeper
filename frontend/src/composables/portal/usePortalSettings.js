/**
 * usePortalSettings — orchestrates the premium settings page state.
 *
 * Responsibilities:
 * - Snapshot the profile into a flat editable form.
 * - Track which fields are dirty + provide reset / save.
 * - Expose the live check of the username (``useDisplayNameCheck``).
 * - Surface backend errors (`display_name_<reason>`) as i18n-translated
 *   toasts at the consumer level.
 *
 * The composable exports a per-instance state factory (no module-scope
 * sharing) — different mounts of /portal/settings should not bleed
 * dirty state into each other.
 */
import { computed, reactive, ref, watch } from 'vue'

import { useApi } from '@/composables/useApi'
import { useDisplayNameCheck } from '@/composables/portal/useDisplayNameCheck'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'

// The page has room for every free name the server proposes.
const SUGGESTIONS_SHOWN = 5

const FIELDS = [
  'display_name',
  'bio',
  'language',
  'hide_adult',
  'is_public',
  'selected_title',
  'avatar_effect',
  'favorite_genres',
]

function snapshot(profile) {
  if (!profile) return {}
  return {
    display_name: profile.display_name || '',
    bio: profile.bio || '',
    language: profile.language ?? null,
    hide_adult: profile.hide_adult !== false,
    is_public: profile.is_public !== false,
    selected_title: profile.selected_title || null,
    avatar_effect: profile.avatar_effect || null,
    favorite_genres: Array.isArray(profile.favorite_genres) ? [...profile.favorite_genres] : [],
  }
}

function deepEqual(a, b) {
  if (a === b) return true
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return false
    return a.every((v, i) => v === b[i])
  }
  return false
}

export function usePortalSettings() {
  const { profile, updateProfile } = usePortalAuth()
  const { apiGet, apiDelete, apiFetch } = useApi()

  const form = reactive(snapshot(profile.value))
  const pristine = ref(snapshot(profile.value))

  const saving = ref(false)
  const lastSaveError = ref(null)

  const usernameState = reactive({
    must_set: false,
    locked: false,
    locked_until: null,
    lock_days: 180,
    current: '',
  })
  const {
    state: usernameCheck,
    check: checkUsername,
    refuse: refuseUsername,
  } = useDisplayNameCheck({ suggestionsShown: SUGGESTIONS_SHOWN })

  const edited = k => !deepEqual(form[k], pristine.value[k])

  // The profile also changes without a save (a new photo, the session read again):
  // what is being typed stays.
  watch(profile, next => {
    if (!next) return
    const fresh = snapshot(next)
    for (const k of FIELDS) if (!edited(k)) form[k] = fresh[k]
    pristine.value = fresh
  })

  const dirty = computed(() => FIELDS.some(edited))

  function discard() {
    Object.assign(form, pristine.value)
    lastSaveError.value = null
  }

  function buildPayload() {
    return Object.fromEntries(FIELDS.filter(edited).map(k => [k, form[k]]))
  }

  async function save() {
    if (!dirty.value || saving.value) return { ok: true, skipped: true }
    saving.value = true
    lastSaveError.value = null
    try {
      const payload = buildPayload()
      const updated = await updateProfile(payload)
      if (updated) {
        const fresh = snapshot(updated)
        // The server may store a field otherwise than it was typed (a trimmed name).
        for (const k of Object.keys(payload)) {
          if (deepEqual(form[k], payload[k])) form[k] = fresh[k]
        }
        pristine.value = fresh
      }
      return { ok: true, profile: updated }
    } catch (err) {
      const detail = err?.data?.detail || err?.message || 'unknown'
      lastSaveError.value = detail
      return { ok: false, error: detail }
    } finally {
      saving.value = false
    }
  }

  async function fetchUsernameState() {
    try {
      const res = await apiGet('/api/portal/profiles/me/username-state')
      if (res) Object.assign(usernameState, res)
    } catch {
      // Non-blocking; the page still renders without the cooldown badge.
    }
  }

  async function uploadAvatar(file) {
    const data = new FormData()
    data.append('file', file)
    // ``apiFetch`` detects FormData and skips the JSON Content-Type header,
    // letting the browser set the correct multipart boundary.
    const res = await apiFetch('/api/portal/profiles/me/avatar', {
      method: 'POST',
      body: data,
    })
    return res ? await res.json() : null
  }

  async function deleteCustomAvatar() {
    return apiDelete('/api/portal/profiles/me/avatar')
  }

  return {
    form,
    dirty,
    saving,
    lastSaveError,
    usernameState,
    usernameCheck,
    fetchUsernameState,
    checkUsername,
    refuseUsername,
    save,
    discard,
    uploadAvatar,
    deleteCustomAvatar,
  }
}
