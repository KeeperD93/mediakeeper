/**
 * Covers the library criterion of an XP boost: the form offers the libraries the
 * server lists, a library checked puts the actions it cannot pay out of reach (and
 * drops those already checked), and a row names the libraries of a bonus — a
 * library dropped from the media server included.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const apiGet = vi.fn()
const apiPut = vi.fn()
const apiPost = vi.fn()
const apiDelete = vi.fn()
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet, apiPost, apiPut, apiDelete }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => vi.fn() }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: k => k }) }))
// The view reads a date helper that pulls the whole i18n instance in.
vi.mock('@/utils/datetime', () => ({ localizedDateTime: () => '1 December 2026' }))

import AdminXpEvents from '@/components/portal/admin/AdminXpEvents.vue'
import XpEventForm from '@/components/portal/admin/AdminXpEvents/XpEventForm.vue'
import XpEventRow from '@/components/portal/admin/AdminXpEvents/XpEventRow.vue'

const LIBRARIES = [
  { id: 'lib-noel', name: 'Christmas' },
  { id: 'lib-films', name: 'Films' },
]
const EVENT = {
  id: 1,
  name: 'Christmas Boost',
  multiplier: 2,
  starts_at: '2026-12-01T00:00:00+00:00',
  ends_at: '2026-12-31T23:00:00+00:00',
  action_filter: null,
  title_criteria: { libraries: ['lib-noel'] },
  enabled: true,
  is_active: true,
}

const WATCH_ACTIONS = ['watch_movie', 'watch_episode']

function mountForm(selectedActions = [], selectedLibraries = []) {
  return mount(XpEventForm, {
    props: {
      form: {
        name: 'X',
        description: '',
        multiplier: 2,
        starts_at: '',
        ends_at: '',
        enabled: true,
      },
      selectedActions,
      selectedLibraries,
      availableActions: ['watch_movie', 'daily_login'],
      libraries: LIBRARIES,
      watchActions: WATCH_ACTIONS,
      canSave: true,
    },
    global: { mocks: { $t: k => k }, stubs: { Teleport: true, X: true } },
  })
}

describe('XpEventForm libraries', () => {
  it('offers every library the server lists', () => {
    const form = mountForm()
    const labels = form.findAll('.pt-action-row span').map(n => n.text())
    expect(labels).toContain('Christmas')
    expect(labels).toContain('Films')
  })

  it('puts the actions a library cannot pay out of reach', () => {
    const form = mountForm([], ['lib-noel'])
    const boxes = form.findAll('.pt-action-row input[type="checkbox"]')
    // 1 "all actions" + watch_movie + daily_login, then the library rows.
    expect(boxes[1].attributes('disabled')).toBeUndefined() // watch_movie
    expect(boxes[2].attributes('disabled')).toBeDefined() // daily_login
  })

  it('drops the actions a library cannot pay when one is checked', async () => {
    const form = mountForm(['daily_login', 'watch_movie'], [])
    const libraryBox = form.findAll('.pt-action-row input[type="checkbox"]').at(-2)

    await libraryBox.setValue(true)

    expect(form.props('selectedLibraries')).toEqual([])
    expect(form.emitted('update:selectedLibraries').at(-1)[0]).toEqual(['lib-noel'])
    expect(form.emitted('update:selectedActions').at(-1)[0]).toEqual(['watch_movie'])
  })
})

describe('XpEventRow libraries', () => {
  it('names the libraries of a bonus, and says when one is gone', () => {
    const row = mount(XpEventRow, {
      props: {
        ev: { ...EVENT, title_criteria: { libraries: ['lib-noel', 'lib-gone'] } },
        formatDate: () => '—',
        libraryNames: { 'lib-noel': 'Christmas' },
      },
      global: { mocks: { $t: k => k }, stubs: { Trash2: true } },
    })

    const names = row.findAll('.pt-xp-filter--library').map(n => n.text())
    expect(names).toEqual(['Christmas', 'portal.admin.xpEvents.libraryGone'])
  })
})

describe('AdminXpEvents libraries', () => {
  beforeEach(() => {
    apiGet.mockReset()
    apiPut.mockReset()
    apiGet.mockImplementation(url =>
      Promise.resolve(url.endsWith('/libraries') ? { items: LIBRARIES } : { items: [EVENT] }),
    )
    apiPut.mockResolvedValue({})
  })

  it('sends the libraries of the bonus it saves', async () => {
    const view = mount(AdminXpEvents, {
      global: {
        mocks: { $t: k => k },
        stubs: { XpEventForm: true, XpEventRow: true },
      },
    })
    await flushPromises()

    view.findComponent({ name: 'XpEventRow' }).vm.$emit('edit', EVENT)
    await flushPromises()
    await view.findComponent({ name: 'XpEventForm' }).vm.$emit('submit')
    await flushPromises()

    expect(apiPut).toHaveBeenCalledWith(
      '/api/portal/admin/xp-events/1',
      expect.objectContaining({ title_criteria: { libraries: ['lib-noel'] } }),
    )
  })
})
