/**
 * The list of what tells a member, read with the texts it ships: families folded with
 * their state, locked lines, and a change saved at once or put back.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const mocks = vi.hoisted(() => ({ apiGet: vi.fn(), apiPatch: vi.fn(), showToast: vi.fn() }))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet: mocks.apiGet, apiPatch: mocks.apiPatch }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: mocks.showToast }) }))

import i18n from '@/i18n'
import NotificationChoices from '@/components/portal/NotificationChoices.vue'

const line = (kind, enabled = true, mandatory = false) => ({ kind, enabled, mandatory })
const families = () => [
  { key: 'requests', situations: [line('request_approved'), line('request_available')] },
  {
    key: 'library',
    situations: [line('list_item_available'), line('favorite_genre_added', false)],
  },
  {
    key: 'server',
    situations: [line('news_published', true, true), line('portal_version_released')],
  },
]

async function list() {
  const wrapper = mount(NotificationChoices, {
    props: { level: 3 },
    attachTo: document.body,
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await flushPromises()
  return wrapper
}

const heads = wrapper => wrapper.findAll('.nch-toggle')
const states = wrapper => wrapper.findAll('.nch-state').map(state => state.text())
const boxOf = (wrapper, text) =>
  wrapper
    .findAll('.nch-line')
    .find(row => row.text().includes(text))
    .get('input')
const patched = () => mocks.apiPatch.mock.calls.map(([, body]) => body.situations)

/** A save that waits for the test to let it end. */
function heldSave() {
  let end
  mocks.apiPatch.mockImplementationOnce(
    () => new Promise((resolve, reject) => (end = { resolve, reject })),
  )
  return { ok: () => end.resolve({}), refuse: () => end.reject(new Error('invalid_situation')) }
}

beforeEach(() => {
  vi.clearAllMocks()
  document.body.innerHTML = ''
  i18n.global.locale.value = 'fr'
  mocks.apiGet.mockResolvedValue({ families: families() })
  mocks.apiPatch.mockReset().mockResolvedValue({})
  vi.spyOn(console, 'error').mockImplementation(() => {})
})

describe('the families', () => {
  it('come folded, each with its state', async () => {
    const wrapper = await list()

    expect(wrapper.findAll('h3 .nch-name').map(name => name.text())).toEqual([
      'Vos demandes',
      'La bibliothèque',
      'Le serveur',
    ])
    expect(states(wrapper)).toEqual(['Tout activé', '1 sur 2', 'Tout activé'])
    expect(heads(wrapper).map(head => head.attributes('aria-expanded'))).toEqual(
      Array(3).fill('false'),
    )
    expect(wrapper.findAll('.nch-lines').some(lines => lines.isVisible())).toBe(false)
  })

  it('open on their own, without closing one another', async () => {
    const wrapper = await list()

    await heads(wrapper)[0].trigger('click')
    await heads(wrapper)[2].trigger('click')
    const controlled = heads(wrapper).map(head =>
      wrapper.get(`[id="${head.attributes('aria-controls')}"]`).isVisible(),
    )
    expect(controlled).toEqual([true, false, true])

    await heads(wrapper)[0].trigger('click')
    expect(heads(wrapper)[0].attributes('aria-expanded')).toBe('false')
  })
})

describe('the lines', () => {
  it('lock what always tells, and say so', async () => {
    const wrapper = await list()

    const locked = wrapper.findAll('.nch-line.is-locked')
    expect(locked).toHaveLength(1)
    expect(locked[0].text()).toContain('Une nouvelle actualité')
    expect(locked[0].text()).toContain('Toujours activé')
    expect(locked[0].get('input').element).toMatchObject({ checked: true, disabled: true })
  })

  it('save a change at once, that line alone, and count again', async () => {
    const wrapper = await list()

    await boxOf(wrapper, 'Votre demande est acceptée').setValue(false)
    await flushPromises()

    expect(patched()).toEqual([{ request_approved: false }])
    expect(mocks.apiPatch.mock.calls[0][0]).toBe('/api/portal/notification-settings')
    expect(states(wrapper)[0]).toBe('1 sur 2')
    expect(mocks.showToast).not.toHaveBeenCalled()
  })

  it('go back to what they were when the server refuses, with a message', async () => {
    mocks.apiPatch.mockRejectedValueOnce(new Error('invalid_situation'))
    const wrapper = await list()
    const box = boxOf(wrapper, 'Votre demande est acceptée')

    await box.setValue(false)
    await flushPromises()

    expect(box.element.checked).toBe(true)
    expect(states(wrapper)[0]).toBe('Tout activé')
    expect(mocks.showToast).toHaveBeenCalledExactlyOnceWith(
      'Ce choix n’a pas été enregistré. Réessayez.',
      'err',
    )
  })

  it('wait for the save under way, then go together', async () => {
    const first = heldSave()
    const wrapper = await list()

    await boxOf(wrapper, 'Votre demande est acceptée').setValue(false)
    await boxOf(wrapper, 'Votre demande est disponible').setValue(false)
    await boxOf(wrapper, 'genres préférés').setValue(true)
    expect(patched()).toEqual([{ request_approved: false }])

    first.ok()
    await flushPromises()
    expect(patched()[1]).toEqual({ request_available: false, favorite_genre_added: true })
    expect(patched()).toHaveLength(2)
  })

  it('keep the last word on a line whose first save is refused', async () => {
    const first = heldSave()
    const wrapper = await list()
    const box = boxOf(wrapper, 'Votre demande est acceptée')

    await box.setValue(false)
    await box.setValue(true)
    await box.setValue(false)
    first.refuse()
    await flushPromises()

    expect(box.element.checked).toBe(false)
    expect(patched()).toEqual([{ request_approved: false }, { request_approved: false }])
  })

  it('go back to what the server holds, not to the click before', async () => {
    const wrapper = await list()
    const box = boxOf(wrapper, 'Votre demande est acceptée')
    const first = heldSave()

    await box.setValue(false)
    await box.setValue(true)
    await box.setValue(false)
    mocks.apiPatch.mockRejectedValueOnce(new Error('http_502'))
    first.ok()
    await flushPromises()

    // The first save went through: off is what the server holds.
    expect(box.element.checked).toBe(false)
    expect(mocks.showToast).toHaveBeenCalledTimes(1)
  })

  it('save the others when one among them is no longer theirs', async () => {
    const first = heldSave()
    const wrapper = await list()
    await boxOf(wrapper, 'genres préférés').setValue(true)
    await boxOf(wrapper, 'Votre demande est acceptée').setValue(false)
    await boxOf(wrapper, 'Votre demande est disponible').setValue(false)
    mocks.apiPatch.mockImplementation(async (_url, { situations }) => {
      if ('request_available' in situations) throw new Error('invalid_situation')
    })

    first.ok()
    await flushPromises()

    expect(patched().slice(2)).toEqual([{ request_approved: false }, { request_available: false }])
    expect(boxOf(wrapper, 'Votre demande est acceptée').element.checked).toBe(false)
    expect(boxOf(wrapper, 'Votre demande est disponible').element.checked).toBe(true)
    expect(mocks.showToast).toHaveBeenCalledTimes(1)
  })

  it('show a choice still on its way when the list was left meanwhile', async () => {
    const save = heldSave()
    const left = await list()
    await boxOf(left, 'Votre demande est acceptée').setValue(false)
    left.unmount()

    const back = await list()
    expect(mocks.apiGet).toHaveBeenCalledTimes(1)
    const [requests, ...others] = families()
    requests.situations[0].enabled = false
    mocks.apiGet.mockResolvedValue({ families: [requests, ...others] })
    save.ok()
    await flushPromises()

    expect(boxOf(back, 'Votre demande est acceptée').element.checked).toBe(false)
  })
})

it('offers another try when the list cannot be read', async () => {
  mocks.apiGet.mockRejectedValueOnce(new Error('http_502'))
  const wrapper = await list()
  expect(wrapper.get('[role="alert"]').text()).toContain('Vos choix n’ont pas pu être chargés.')

  await wrapper.get('.nch-retry').trigger('click')
  await flushPromises()

  expect(heads(wrapper)).toHaveLength(3)
})
