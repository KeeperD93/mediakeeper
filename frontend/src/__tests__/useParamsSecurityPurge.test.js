/**
 * Settings > Security — the admin purge of the attempts log: it asks first, names the
 * span the server reported, says how many rows went, and reports its own failure.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { TOAST_TYPE } from '@/constants/toast'

const mocks = vi.hoisted(() => ({
  apiGet: vi.fn(),
  apiPost: vi.fn(),
  apiDelete: vi.fn(),
  showToast: vi.fn(),
  confirm: vi.fn(),
  t: vi.fn((key, named) => key + (named ? JSON.stringify(named) : '')),
}))
const MESSAGES = vi.hoisted(() => ({
  'settings.security.purgeFailed': 'The purge failed.',
}))

vi.mock('@/i18n', () => ({ default: { global: { t: key => MESSAGES[key] ?? key } } }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: mocks.t, te: () => false }) }))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet: mocks.apiGet, apiPost: mocks.apiPost, apiDelete: mocks.apiDelete }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: mocks.showToast }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => mocks.confirm }))

import { useParamsSecurity } from '@/composables/useParamsSecurity'

describe('useParamsSecurity — purging the attempts log', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.apiGet.mockImplementation(url =>
      Promise.resolve(
        url.startsWith('/api/security/attempts')
          ? { items: [], retention_days: 90 }
          : { items: [], scheme: 'https' },
      ),
    )
    mocks.apiPost.mockResolvedValue({ deleted: 4 })
    mocks.confirm.mockResolvedValue(true)
  })

  it('asks with the span the server reported, purges, then says the count', async () => {
    const s = useParamsSecurity()
    await s.refresh()

    expect(await s.purgeAttempts()).toBe(true)
    expect(mocks.t).toHaveBeenCalledWith('settings.security.purgeConfirmMessage', { days: 90 })
    expect(mocks.apiPost).toHaveBeenCalledWith('/api/security/attempts/purge')
    expect(mocks.t).toHaveBeenCalledWith('settings.security.purged', 4)
    expect(mocks.showToast.mock.calls.at(-1)?.[1]).toBe(TOAST_TYPE.OK)
  })

  it('purges nothing when the confirmation is declined', async () => {
    mocks.confirm.mockResolvedValue(false)
    const s = useParamsSecurity()

    expect(await s.purgeAttempts()).toBe(false)
    expect(mocks.apiPost).not.toHaveBeenCalled()
  })

  it('reports a failed purge with its own message', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    mocks.apiPost.mockRejectedValue(new Error('Failed to fetch'))
    const s = useParamsSecurity()

    expect(await s.purgeAttempts()).toBe(false)
    expect(mocks.showToast).toHaveBeenCalledWith('The purge failed.', TOAST_TYPE.ERR)
  })
})
