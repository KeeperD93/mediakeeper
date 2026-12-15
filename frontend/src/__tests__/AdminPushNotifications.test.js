/**
 * The administrator's Notifications tab: the instance switch, the contact it
 * signs with, and the state of the chain it reads back.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const apiGet = vi.fn()
const apiPatch = vi.fn()
const showToast = vi.fn()
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet, apiPatch }) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: k => k, locale: { value: 'fr' } }) }))

import AdminPushNotifications from '@/components/portal/admin/AdminPushNotifications.vue'

const SETTINGS = {
  anonymize_requests: false,
  allow_adult_requests: false,
  'requests.auto_cleanup_days': 0,
  'chat.retention_days': 365,
  hero_trend_count: 10,
  'events.max_participants_min': 5,
  'events.max_participants_max': 20,
  default_language: '',
  'push.enabled': true,
  'push.subject': '',
}

const STATUS = {
  keys_ready: true,
  contact_ready: false,
  devices: 3,
  last_error_at: null,
}

function answer(url) {
  if (url.endsWith('/push/status')) return Promise.resolve({ ...STATUS })
  return Promise.resolve({ ...SETTINGS })
}

function buildTab() {
  return mount(AdminPushNotifications, {
    global: {
      mocks: { $t: k => k },
      stubs: {
        MkToggle: {
          props: ['modelValue'],
          template:
            '<button class="mk-toggle-stub" @click="$emit(\'update:model-value\', !modelValue)" />',
        },
        SettingsSection: { template: '<div><slot /></div>' },
        SettingRow: { template: '<div><slot /></div>' },
      },
    },
  })
}

describe('AdminPushNotifications', () => {
  beforeEach(() => {
    apiGet.mockReset().mockImplementation(answer)
    apiPatch.mockReset().mockImplementation(() => Promise.resolve({ ...SETTINGS }))
    showToast.mockClear()
  })

  it('reads the settings and the state of the chain on open', async () => {
    const w = buildTab()
    await flushPromises()

    const urls = apiGet.mock.calls.map(([url]) => url)
    expect(urls).toContain('/api/portal/admin/settings')
    expect(urls).toContain('/api/portal/push/status')
    w.unmount()
  })

  it('shows what the chain holds and what it misses', async () => {
    const w = buildTab()
    await flushPromises()

    const text = w.text()
    expect(text).toContain('portal.admin.push.keysPresent')
    expect(text).toContain('portal.admin.push.contactAbsent')
    expect(text).toContain('3')
    expect(text).toContain('portal.admin.push.noError')
    w.unmount()
  })

  it('sends only the switch when only the switch was touched', async () => {
    const w = buildTab()
    await flushPromises()

    await w.get('.mk-toggle-stub').trigger('click')
    await w.get('.set-bar-btn--primary').trigger('click')
    await flushPromises()

    expect(apiPatch).toHaveBeenCalledWith('/api/portal/admin/settings', {
      'push.enabled': false,
    })
    w.unmount()
  })

  it('sends the contact the administrator typed', async () => {
    const w = buildTab()
    await flushPromises()

    await w.get('input[type="text"]').setValue('admin@example.com')
    await w.get('.set-bar-btn--primary').trigger('click')
    await flushPromises()

    expect(apiPatch).toHaveBeenCalledWith('/api/portal/admin/settings', {
      'push.subject': 'admin@example.com',
    })
    w.unmount()
  })

  it('reads the state back once a contact has been saved', async () => {
    const w = buildTab()
    await flushPromises()
    const before = apiGet.mock.calls.filter(([url]) => url.endsWith('/push/status')).length

    await w.get('input[type="text"]').setValue('admin@example.com')
    await w.get('.set-bar-btn--primary').trigger('click')
    await flushPromises()

    const after = apiGet.mock.calls.filter(([url]) => url.endsWith('/push/status')).length
    expect(after).toBe(before + 1)
    w.unmount()
  })

  it('tells the administrator when the state cannot be read', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    apiGet.mockImplementation(url =>
      url.endsWith('/push/status')
        ? Promise.reject(new Error('500'))
        : Promise.resolve({ ...SETTINGS }),
    )

    const w = buildTab()
    await flushPromises()

    expect(showToast).toHaveBeenCalled()
    w.unmount()
  })
})
