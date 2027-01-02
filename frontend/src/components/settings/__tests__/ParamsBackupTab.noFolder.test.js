/**
 * A new installation names no folder for the backups: the page says what to add
 * and keeps saying it, instead of a loading failure that goes away.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { BACKUP_DIRECTORY_MISSING } from '@/constants/backup'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const mocks = vi.hoisted(() => ({ apiGet: vi.fn(), apiFetch: vi.fn(), showToast: vi.fn() }))

vi.mock('@/i18n', () => ({ default: { global: { t: key => key } } }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet: mocks.apiGet, apiFetch: mocks.apiFetch }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: mocks.showToast }) }))

import ParamsBackupTab from '@/components/settings/ParamsBackupTab.vue'

const MESSAGE = `common.apiError.${BACKUP_DIRECTORY_MISSING}`
const open = async () => {
  const page = mount(ParamsBackupTab)
  await flushPromises()
  return page
}

describe('backup settings without a folder', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })

  it('says what to add in the page, until a folder is there', async () => {
    mocks.apiGet.mockRejectedValue(new Error(BACKUP_DIRECTORY_MISSING))
    const page = await open()

    expect(page.get('[role="alert"]').text()).toBe(MESSAGE)
    expect(page.get('.backup-dest-input').element.value).toBe('')
    expect(mocks.showToast).not.toHaveBeenCalled()
    page.unmount()

    mocks.apiGet.mockResolvedValue({ backup_dir: '/srv/backups', retention_days: 30, backups: [] })
    const again = await open()

    expect(again.find('[role="alert"]').exists()).toBe(false)
    expect(again.get('.backup-dest-input').element.value).toBe('/srv/backups')
    again.unmount()
  })

  it('names the variable to add in both languages', () => {
    for (const { common } of [fr, en]) {
      expect(common.apiError[BACKUP_DIRECTORY_MISSING]).toContain('BACKUP_PATH')
    }
  })
})
