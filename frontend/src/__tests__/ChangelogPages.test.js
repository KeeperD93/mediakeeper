/**
 * The two pages of the changelog: one version at a time, and a member never sees the
 * administration's side.
 */
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ChangelogView from '@/views/ChangelogView.vue'
import PortalChangelogView from '@/views/portal/PortalChangelogView.vue'

const { apiGet, apiPost } = vi.hoisted(() => ({ apiGet: vi.fn(), apiPost: vi.fn() }))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet, apiPost }) }))
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key, locale: { value: 'fr' } }),
}))

beforeAll(() => {
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  )
  Element.prototype.scrollTo ??= () => {}
})
beforeEach(() => {
  vi.clearAllMocks()
  apiPost.mockResolvedValue({})
})
const COMBINED = {
  versions: [
    {
      version: '1.2.3',
      date: '2026-02-01',
      admin: { Added: ['Aide — un'] },
      portal: { Fixed: ['Accueil — deux'] },
    },
    { version: '1.2.2', date: '2025-12-01', admin: { Fixed: ['Suivi — trois'] }, portal: null },
  ],
}
const PORTAL = {
  current_version: '1.2.4',
  versions: [{ version: '1.2.4', date: '2026-02-01', categories: { Added: ['Accueil — quatre'] } }],
}
async function show(view) {
  const wrapper = mount(view, { global: { stubs: { MkSpinner: true } } })
  await flushPromises()
  return wrapper
}
const lines = wrapper => wrapper.findAll('.clg-lines li').map(line => line.text())

describe('the page of the administration', () => {
  it('reads one version at a time, from the keyboard too', async () => {
    apiGet.mockResolvedValue(COMBINED)
    const wrapper = await show(ChangelogView)
    expect(apiGet).toHaveBeenCalledWith('/api/changelog/combined?lang=fr')
    expect(apiPost).toHaveBeenCalledWith('/api/changelog/combined/seen', {})
    expect(lines(wrapper)).toEqual(['Aide · Un'])
    expect(wrapper.findAll('.clg-side')).toHaveLength(2)

    const versions = wrapper.findAll('[role=radio]')
    expect(versions.map(one => one.attributes('tabindex'))).toEqual(['0', '-1'])
    // The year is told only where it is another one.
    expect(versions.map(one => /20\d\d/.test(one.get('small').text()))).toEqual([false, true])
    await versions[0].trigger('keydown', { key: 'ArrowRight' })
    expect(versions[1].attributes('aria-checked')).toBe('true')
    expect(lines(wrapper)).toEqual(['Suivi · Trois'])
    expect(wrapper.find('.clg-side').exists()).toBe(false)
    await versions[1].trigger('keydown', { key: 'ArrowRight' })
    expect(versions[1].attributes('aria-checked')).toBe('true')
  })

  it('says it could not load, and that there is nothing yet', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    apiGet.mockRejectedValue(new Error('network'))
    expect((await show(ChangelogView)).get('.clg-empty').text()).toBe('changelog.loadError')
    apiGet.mockResolvedValue({ versions: [] })
    expect((await show(ChangelogView)).get('.clg-empty').text()).toBe('changelog.empty')
  })

  it('is read even when the marker cannot be set', async () => {
    apiGet.mockResolvedValue(COMBINED)
    apiPost.mockRejectedValue(new Error('network'))
    expect(lines(await show(ChangelogView))).toHaveLength(1)
  })
})

it('gives a member the portal alone, and marks its version as read', async () => {
  apiGet.mockResolvedValue(PORTAL)
  const wrapper = await show(PortalChangelogView)
  expect(apiGet).toHaveBeenCalledWith('/api/portal/changelog/?lang=fr')
  expect(apiPost).toHaveBeenCalledWith('/api/portal/changelog/seen', { version: '1.2.4' })
  expect(lines(wrapper)).toEqual(['Accueil · Quatre'])
  expect(wrapper.find('.clg-side').exists()).toBe(false)
})
