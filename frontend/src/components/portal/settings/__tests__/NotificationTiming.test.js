/**
 * When a member's phone may be told, read with the texts it ships: two switches, the hours
 * behind each, and every change saved on its own or put back.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const mocks = vi.hoisted(() => ({ apiGet: vi.fn(), apiPatch: vi.fn(), showToast: vi.fn() }))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet: mocks.apiGet, apiPatch: mocks.apiPatch }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: mocks.showToast }) }))

import i18n from '@/i18n'
import NotificationTiming from '../NotificationTiming.vue'

const TIMING_URL = '/api/portal/notification-settings/timing'
const DEFAULTS = {
  quiet_enabled: false,
  quiet_from: '23:00',
  quiet_until: '07:00',
  summary_enabled: false,
  summary_at: '09:00',
  timezone: 'Europe/Paris',
}
let server

async function screen(stored = {}) {
  server = { ...DEFAULTS, ...stored }
  const wrapper = mount(NotificationTiming, {
    attachTo: document.body,
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await flushPromises()
  return wrapper
}

const switches = wrapper => wrapper.findAll('input[type="checkbox"]')
const hours = wrapper => wrapper.findAll('input[type="time"]')
const sent = () => mocks.apiPatch.mock.calls.map(([, body]) => body)
const settle = async () => {
  vi.advanceTimersByTime(800)
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.clearAllMocks()
  document.body.innerHTML = ''
  i18n.global.locale.value = 'fr'
  mocks.apiGet.mockReset().mockImplementation(async () => ({ ...server }))
  mocks.apiPatch.mockReset().mockImplementation(async (_url, body) => {
    server = { ...server, ...body }
    return { ...server }
  })
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => vi.useRealTimers())

describe('at the start', () => {
  it('shows both off, and no hour', async () => {
    const wrapper = await screen()

    expect(mocks.apiGet).toHaveBeenCalledExactlyOnceWith(TIMING_URL)
    expect(switches(wrapper).map(box => box.element.checked)).toEqual([false, false])
    expect(hours(wrapper)).toHaveLength(0)
    expect(wrapper.text()).toContain('Ces heures sont celles du serveur : Europe/Paris.')
    expect(wrapper.text()).toContain('Arrivent toujours aussitôt : une maintenance')
  })

  it('says the settings could not be read, and reads them again when asked', async () => {
    mocks.apiGet.mockRejectedValueOnce(new Error('http_502'))
    const wrapper = await screen()
    expect(wrapper.get('[role="alert"]').text()).toContain('n’ont pas pu être chargés')

    await wrapper.get('.nti-retry').trigger('click')
    await flushPromises()

    expect(switches(wrapper)).toHaveLength(2)
  })
})

describe('the quiet hours', () => {
  it('are saved as the switch moves, and come filled with the usual hours', async () => {
    const wrapper = await screen()

    await switches(wrapper)[0].setValue(true)
    await flushPromises()

    expect(mocks.apiPatch).toHaveBeenCalledExactlyOnceWith(TIMING_URL, { quiet_enabled: true })
    expect(hours(wrapper).map(hour => hour.element.value)).toEqual(['23:00', '07:00'])
    expect(wrapper.findAll('.nti-hour').map(label => label.text())).toEqual(['De', 'à'])
  })

  it('wait for the hour being typed to settle, and send it once', async () => {
    const wrapper = await screen({ quiet_enabled: true })

    await hours(wrapper)[0].setValue('02:00')
    vi.advanceTimersByTime(500)
    await hours(wrapper)[0].setValue('22:00')
    vi.advanceTimersByTime(500)
    expect(sent()).toEqual([])
    await hours(wrapper)[0].setValue('22:30')
    await settle()

    expect(sent()).toEqual([{ quiet_from: '22:30' }])
  })

  it('say so when they end as they start, and send nothing until they no longer do', async () => {
    const wrapper = await screen({ quiet_enabled: true })

    await hours(wrapper)[0].setValue('07:00')
    await settle()

    expect(wrapper.get('[role="alert"]').text()).toBe('Choisissez deux heures différentes.')
    expect(hours(wrapper).map(hour => hour.attributes('aria-invalid'))).toEqual(['true', 'true'])
    expect(sent()).toEqual([])

    await hours(wrapper)[1].setValue('08:00')
    await settle()

    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(sent()).toEqual([{ quiet_from: '07:00', quiet_until: '08:00' }])
  })

  it('hold back nothing else while they end as they start', async () => {
    const wrapper = await screen({ quiet_enabled: true })
    await hours(wrapper)[0].setValue('07:00')
    await settle()

    await switches(wrapper)[1].setValue(true)
    await flushPromises()
    await hours(wrapper)[2].setValue('18:30')
    await settle()

    expect(sent()).toEqual([{ summary_enabled: true }, { summary_at: '18:30' }])
    expect(hours(wrapper).map(hour => hour.element.value)).toEqual(['07:00', '07:00', '18:30'])
    expect(wrapper.get('[role="alert"]').text()).toBe('Choisissez deux heures différentes.')
    // They have no end the summary could wait for.
    expect(wrapper.find('.nti-hours [role="status"]').exists()).toBe(false)
  })

  it('forget the two equal hours once turned off, and come back with those that count', async () => {
    const wrapper = await screen({ quiet_enabled: true, quiet_from: '22:15' })
    await hours(wrapper)[0].setValue('07:00')
    await settle()

    await switches(wrapper)[0].setValue(false)
    await settle()

    expect(sent()).toEqual([{ quiet_enabled: false }])
    expect(server.quiet_enabled).toBe(false)

    await switches(wrapper)[0].setValue(true)
    await flushPromises()

    expect(sent()).toEqual([{ quiet_enabled: false }, { quiet_enabled: true }])
    expect(hours(wrapper).map(hour => hour.element.value)).toEqual(['22:15', '07:00'])
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('keep an hour picked just before they were turned off', async () => {
    const wrapper = await screen({ quiet_enabled: true })

    await hours(wrapper)[0].setValue('22:00')
    await switches(wrapper)[0].setValue(false)
    await settle()

    expect(sent()).toEqual([{ quiet_from: '22:00', quiet_enabled: false }])
  })

  it('give back the hour of a field that was emptied', async () => {
    const wrapper = await screen({ quiet_enabled: true })

    await hours(wrapper)[1].setValue('')
    await settle()

    expect(hours(wrapper)[1].element.value).toBe('07:00')
    expect(sent()).toEqual([])
  })
})

describe('the daily summary', () => {
  it('comes at nine, and is moved like the rest', async () => {
    const wrapper = await screen()

    await switches(wrapper)[1].setValue(true)
    await flushPromises()
    expect(hours(wrapper).map(hour => hour.element.value)).toEqual(['09:00'])
    await hours(wrapper)[0].setValue('18:30')
    await settle()

    expect(sent()).toEqual([{ summary_enabled: true }, { summary_at: '18:30' }])
    expect(wrapper.find('.nti-hours [role="status"]').exists()).toBe(false)
  })

  it.each([
    ['06:30', true],
    ['23:00', true],
    ['07:00', false],
    ['22:59', false],
  ])('picked at %s, says whether it waits for the end of the night', async (at, waits) => {
    const wrapper = await screen({ quiet_enabled: true, summary_enabled: true, summary_at: at })

    const note = wrapper.find('.nti-hours [role="status"]')
    expect(note.exists()).toBe(waits)
    if (waits) expect(note.text()).toContain('votre résumé arrivera à 07:00.')
  })

  it('waits for nothing while the quiet hours are off', async () => {
    const wrapper = await screen({ summary_enabled: true, summary_at: '06:30' })

    expect(wrapper.find('.nti-hours [role="status"]').exists()).toBe(false)
  })
})

describe('a save', () => {
  it('that is refused says so and puts the setting back', async () => {
    const wrapper = await screen()
    mocks.apiPatch.mockRejectedValueOnce(new Error('unheard_of'))

    await switches(wrapper)[0].setValue(true)
    await flushPromises()

    expect(switches(wrapper)[0].element.checked).toBe(false)
    expect(hours(wrapper)).toHaveLength(0)
    expect(mocks.showToast).toHaveBeenCalledExactlyOnceWith(
      'Ce réglage n’a pas été enregistré. Réessayez.',
      'err',
    )
  })

  it('waits for the one before it, and never takes back what was changed meanwhile', async () => {
    const wrapper = await screen()
    let end
    mocks.apiPatch.mockImplementationOnce(() => new Promise(resolve => (end = resolve)))

    await switches(wrapper)[0].setValue(true)
    await switches(wrapper)[1].setValue(true)
    expect(sent()).toEqual([{ quiet_enabled: true }])
    server = { ...server, quiet_enabled: true }
    end({ ...server })
    await flushPromises()

    expect(sent()).toEqual([{ quiet_enabled: true }, { summary_enabled: true }])
    expect(switches(wrapper).map(box => box.element.checked)).toEqual([true, true])
  })

  it('still leaves when the page is left right after an hour was picked', async () => {
    const wrapper = await screen({ summary_enabled: true })

    await hours(wrapper)[0].setValue('20:00')
    wrapper.unmount()
    await flushPromises()

    expect(sent()).toEqual([{ summary_at: '20:00' }])
  })
})
