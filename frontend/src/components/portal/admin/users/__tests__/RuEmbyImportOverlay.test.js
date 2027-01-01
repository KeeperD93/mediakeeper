/** Importing the Emby accounts an administrator ticked: a refusal is told, not swallowed. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const { fetchEmbyUnimported, importEmbySelected, showToast } = vi.hoisted(() => ({
  fetchEmbyUnimported: vi.fn(),
  importEmbySelected: vi.fn(),
  showToast: vi.fn(),
}))

vi.mock('@/i18n', () => ({ default: {}, getLocale: () => 'fr' }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))
vi.mock('@/composables/portal/usePortalAdminUsers', () => ({
  usePortalAdminUsers: () => ({ fetchEmbyUnimported, importEmbySelected }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/useApi', () => ({
  resolveApiError: (code, fallback) => `${code} or ${fallback}`,
}))

import { TOAST_TYPE } from '@/constants/toast'
import RuEmbyImportOverlay from '@/components/portal/admin/users/RuEmbyImportOverlay.vue'

const FAILED = 'requestsAdmin.users.toasts.importError'
let wrapper

async function importBob() {
  wrapper = mount(RuEmbyImportOverlay, { props: { open: false }, attachTo: document.body })
  await wrapper.setProps({ open: true })
  await flushPromises()
  await wrapper.get('input[type="checkbox"]').setValue(true)
  await wrapper.get('.ru-btn--primary').trigger('click')
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.spyOn(console, 'error').mockImplementation(() => {})
  fetchEmbyUnimported.mockResolvedValue({ items: [{ emby_user_id: 'emby-bob', username: 'bob' }] })
})

afterEach(() => {
  wrapper.unmount()
  vi.restoreAllMocks()
})

describe('importing accounts', () => {
  it('hands over what was imported', async () => {
    importEmbySelected.mockResolvedValue({ ok: true, created: 1 })
    await importBob()
    expect(importEmbySelected).toHaveBeenCalledWith(['emby-bob'])
    expect(wrapper.emitted('imported')).toEqual([[{ ok: true, created: 1 }]])
    expect(showToast).not.toHaveBeenCalled()
  })

  it('says why it was refused, and can be tried again', async () => {
    importEmbySelected.mockRejectedValue(new Error('recalculation_running'))
    await importBob()
    expect(showToast).toHaveBeenCalledWith(`recalculation_running or ${FAILED}`, TOAST_TYPE.ERR)
    expect(wrapper.emitted('imported')).toBeUndefined()
    expect(wrapper.get('.ru-btn--primary').attributes('disabled')).toBeUndefined()
  })
})
