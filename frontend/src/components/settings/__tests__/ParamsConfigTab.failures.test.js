/** The services screen when a change is refused: it is said, and the switches go back. */
import { beforeEach, describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const { api, showToast } = vi.hoisted(() => ({
  api: { apiGet: vi.fn(), apiPost: vi.fn() },
  showToast: vi.fn(),
}))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => api,
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/components/settings/FeedbackConfigSection.vue', () => ({
  default: { template: '<div />' },
}))

import ParamsConfigTab from '@/components/settings/ParamsConfigTab.vue'
import i18n from '@/i18n'

const DEFINITION = {
  source_a: { type: 'source_media', label: 'Source A', fields: [] },
  source_b: { type: 'source_media', label: 'Source B', fields: [] },
  tmdb: { type: 'api', label: 'TMDB', fields: [{ key: 'api_key', label: 'Key' }] },
}

async function openScreen() {
  const screen = mount(ParamsConfigTab, {
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await flushPromises()
  const switches = () => screen.findAll('.tc-switch input').map(box => box.element.checked)
  return { screen, switches }
}

beforeEach(() => {
  vi.resetAllMocks()
  i18n.global.locale.value = 'en'
  vi.spyOn(console, 'error').mockImplementation(() => {})
  api.apiGet.mockImplementation(url =>
    Promise.resolve(
      url.endsWith('/definition') ? DEFINITION : { source_a: { enabled: true }, tmdb: {} },
    ),
  )
})

describe('the services screen', () => {
  it('turns the other media source off with one call, as the server does', async () => {
    api.apiPost.mockResolvedValue({})
    const { screen, switches } = await openScreen()
    expect(switches()).toEqual([true, false, false])
    await screen.findAll('.tc-switch input')[1].setValue(true)
    await flushPromises()

    expect(api.apiPost.mock.calls).toEqual([['/api/settings/tools/source_b', { enabled: true }]])
    expect(switches()).toEqual([false, true, false])
    expect(showToast.mock.calls).toEqual([['Source B Enabled', 'ok', 2000]])
    screen.unmount()
  })

  it('puts every switch back when the change is refused, and says so', async () => {
    api.apiPost.mockRejectedValue(new Error('http_500'))
    const { screen, switches } = await openScreen()
    await screen.findAll('.tc-switch input')[1].setValue(true)
    await flushPromises()

    expect(switches()).toEqual([true, false, false])
    expect(showToast.mock.calls).toEqual([[i18n.global.t('settings.saveError'), 'err']])
    screen.unmount()
  })

  it('says why an address is refused', async () => {
    api.apiPost.mockRejectedValue(new Error('invalid_url_scheme'))
    const { screen } = await openScreen()
    screen.findAllComponents({ name: 'ToolCard' })[2].vm.$emit('save', { api_key: 'k' })
    await flushPromises()

    expect(showToast.mock.calls).toEqual([
      ['The address must start with http:// or https://.', 'err'],
    ])
    screen.unmount()
  })

  it('says it when the services cannot be read', async () => {
    api.apiGet.mockRejectedValue(new Error('http_502'))
    const { screen } = await openScreen()
    expect(showToast.mock.calls).toEqual([['Load failed.', 'err']])
    screen.unmount()
  })
})
