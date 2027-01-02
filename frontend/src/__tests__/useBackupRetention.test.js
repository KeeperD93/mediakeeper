/**
 * The box that keeps the last three complete backups: shown as the server applies it, sent with the
 * policy. What the retention deletes after a backup is said, or the list would shrink unexplained.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { TOAST_TYPE } from '@/constants/toast'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const mocks = vi.hoisted(() => ({ apiFetch: vi.fn(), apiGet: vi.fn(), showToast: vi.fn() }))

vi.mock('@/i18n', () => ({ default: { global: { t: key => key } } }))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key, named) => key + (named ? JSON.stringify(named) : '') }),
}))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiFetch: mocks.apiFetch, apiGet: mocks.apiGet }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: mocks.showToast }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => async () => true }))

import { useParamsBackup } from '@/composables/useParamsBackup'

const answers = body => ({ json: async () => body })
const sent = () => JSON.parse(mocks.apiFetch.mock.calls.at(-1)[1].body)

describe('the last three complete backups', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.apiFetch.mockResolvedValue(answers({ success: true }))
  })

  it.each([true, false])('shows the box as the server applies it (%s)', async applied => {
    mocks.apiGet.mockResolvedValue({ retention_days: 30, keep_last_complete: applied, backups: [] })
    const b = useParamsBackup()

    await b.loadBackupInfo()

    expect(b.keepLastComplete.value).toBe(applied)
  })

  it('sends the box with the policy', async () => {
    mocks.apiGet.mockResolvedValue({ retention_days: -4, keep_last_complete: true, backups: [] })
    const b = useParamsBackup()
    await b.loadBackupInfo()

    b.keepLastComplete.value = false
    await b.saveRetention()

    expect(sent()).toEqual({ days: -4, keep_last_complete: false })
  })
})

describe('the old backups deleted after a new one', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.apiGet.mockResolvedValue(null)
  })

  it.each([
    [
      2,
      [
        ['backup.created', TOAST_TYPE.OK],
        ['backup.oldRemoved{"n":2}', TOAST_TYPE.INFO],
      ],
    ],
    [0, [['backup.created', TOAST_TYPE.OK]]],
  ])('says how many went (%i)', async (removed, toasts) => {
    mocks.apiFetch.mockResolvedValue(answers({ success: true, failed_components: [], removed }))

    await useParamsBackup().createBackup()

    expect(mocks.showToast.mock.calls).toEqual(toasts)
  })

  it('words one and several in both languages', async () => {
    const { createI18n } = await vi.importActual('vue-i18n')
    for (const [locale, messages, one, several] of [
      ['fr', fr, /^1 ancienne sauvegarde effacée/, /^3 anciennes sauvegardes effacées/],
      ['en', en, /^1 old backup deleted/, /^3 old backups deleted/],
    ]) {
      const { t } = createI18n({ legacy: false, locale, messages: { [locale]: messages } }).global
      expect(t('backup.oldRemoved', { n: 1 }, 1)).toMatch(one)
      expect(t('backup.oldRemoved', { n: 3 }, 3)).toMatch(several)
    }
  })
})
