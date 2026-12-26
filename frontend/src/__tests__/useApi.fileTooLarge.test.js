/**
 * A file past what a route takes is refused in plain text, with no code: the screens that send
 * one (history import, backup restore) still say that it is too large, not that their action failed.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import i18n from '@/i18n'

vi.mock('@/composables/apiClient', async importOriginal => ({
  ...(await importOriginal()),
  fetchApiResponse: vi.fn(async () => new Response('Content Too Large', { status: 413 })),
}))

import { resolveApiError, useApi } from '@/composables/useApi'

const initial = i18n.global.locale.value
afterEach(() => {
  i18n.global.locale.value = initial
})

describe('a file the server finds too large', () => {
  it.each([
    ['fr', 'Fichier trop volumineux.'],
    ['en', 'File too large.'],
  ])('is said to be so (%s)', async (locale, words) => {
    i18n.global.locale.value = locale
    const refusal = await useApi()
      .apiFetch('/api/stats/import/jellystats', { method: 'POST' })
      .catch(err => err.message)

    for (const action of ['import_failed', 'backup_restore_failed']) {
      expect(resolveApiError(refusal, `common.apiError.${action}`)).toBe(words)
    }
  })
})
