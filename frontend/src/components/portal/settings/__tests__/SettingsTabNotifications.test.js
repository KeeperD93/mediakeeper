/**
 * Notifications tab of the settings: what it offers depends on what the browser
 * allows, and the device list is the person's own.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { ref } from 'vue'

import SettingsTabNotifications from '../SettingsTabNotifications.vue'

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ locale: ref('fr'), t: key => key }),
}))

const showToast = vi.fn()
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))

const push = {
  state: ref('default'),
  registered: ref(false),
  devices: ref([]),
  busy: ref(false),
  enabling: ref(false),
  failure: ref(null),
  instanceReady: ref(true),
  checkInstance: vi.fn(async () => push.instanceReady.value),
  refresh: vi.fn(async () => push.registered.value),
  enable: vi.fn(async () => true),
  disable: vi.fn(async () => undefined),
  loadDevices: vi.fn(async () => push.devices.value),
  forget: vi.fn(async () => undefined),
  sendTest: vi.fn(async () => ({ reached: 1, gone: 0 })),
  resumeUnderWay: vi.fn(() => null),
}
vi.mock('@/composables/portal/usePushDevice', () => ({ usePushDevice: () => push }))
// The list and the hours have their own tests: here, that the tab shows them.
vi.mock('@/components/portal/NotificationChoices.vue', () => ({
  default: { name: 'NotificationChoices', props: ['level'], template: '<ul />' },
}))
vi.mock('@/components/portal/settings/NotificationTiming.vue', () => ({
  default: { name: 'NotificationTiming', template: '<div />' },
}))

async function tab({
  state = 'default',
  registered = false,
  devices = [],
  instanceReady = true,
} = {}) {
  push.state.value = state
  push.registered.value = registered
  push.devices.value = devices
  push.instanceReady.value = instanceReady
  const wrapper = mount(SettingsTabNotifications)
  await flushPromises()
  return wrapper
}

const buttons = wrapper => wrapper.findAll('.pn-actions button').map(b => b.text())

beforeEach(() => {
  vi.clearAllMocks()
  push.busy.value = push.enabling.value = false
  push.failure.value = null
})

describe('what the tab offers', () => {
  it('reads this browser and the device list as it opens', async () => {
    await tab()

    expect(push.refresh).toHaveBeenCalledTimes(1)
    expect(push.loadDevices).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['is over', resolve => resolve()],
    ['fails', (_resolve, reject) => reject(new Error('http_502'))],
  ])('reads them again once the resume under way %s', async (_label, end) => {
    let finish
    push.resumeUnderWay.mockReturnValueOnce(
      new Promise((resolve, reject) => (finish = () => end(resolve, reject))),
    )
    const wrapper = await tab({ state: 'granted' })
    expect(wrapper.text()).toContain('portal.settings.notifications.off')
    push.refresh.mockImplementationOnce(async () => (push.registered.value = true))
    push.loadDevices.mockImplementationOnce(async () => (push.devices.value = [{ id: 7 }]))

    finish()
    await flushPromises()

    expect(wrapper.text()).toContain('portal.settings.notifications.on')
    expect(wrapper.findAll('.pn-device')).toHaveLength(1)
  })

  it('says so, and offers nothing, when the instance itself cannot send', async () => {
    const wrapper = await tab({ instanceReady: false })

    expect(wrapper.text()).toContain('portal.settings.notifications.instanceOff')
    expect(buttons(wrapper)).toEqual([])
  })

  it('asks the portal about the instance as it opens', async () => {
    await tab()

    expect(push.checkInstance).toHaveBeenCalledTimes(1)
  })

  it('offers to turn notifications on when the browser has not been asked', async () => {
    const wrapper = await tab()

    expect(buttons(wrapper)).toEqual(['portal.settings.notifications.enable'])
  })

  it('offers a test and a way out once this browser is registered', async () => {
    const wrapper = await tab({ registered: true })

    expect(buttons(wrapper)).toEqual([
      'portal.settings.notifications.test',
      'portal.settings.notifications.disable',
    ])
  })

  it.each(['insecure', 'unsupported', 'denied'])(
    'offers nothing but the reason when the browser answers %s',
    async state => {
      const wrapper = await tab({ state })

      expect(wrapper.find('.pn-actions').exists()).toBe(false)
      expect(wrapper.text()).toContain(`portal.settings.notifications.${state}`)
    },
  )
})

describe('what notifies the member', () => {
  it.each([
    ['', {}],
    [', even where no device can be reached', { instanceReady: false }],
    [', even where the browser has none', { state: 'unsupported' }],
  ])('is chosen here%s: the bell rings by it too', async (_label, where) => {
    const wrapper = await tab(where)

    expect(wrapper.text()).toContain('portal.notificationChoices.hint')
    const choices = wrapper.getComponent({ name: 'NotificationChoices' })
    expect(choices.props('level')).toBe(4)
    // When comes after what: the hours sit under the list.
    const hours = wrapper.getComponent({ name: 'NotificationTiming' })
    expect(choices.element.compareDocumentPosition(hours.element)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    )
  })
})

describe('the device list', () => {
  it('says when no device is held', async () => {
    const wrapper = await tab()

    expect(wrapper.find('.pn-devices').exists()).toBe(false)
    expect(wrapper.text()).toContain('portal.settings.notifications.devicesEmpty')
  })

  it('names each device and when it was added', async () => {
    const wrapper = await tab({
      devices: [
        { id: 1, label: 'Chrome · Windows', created_at: '2026-12-14T10:00:00Z' },
        { id: 2, label: null, created_at: '2026-12-01T10:00:00Z' },
      ],
    })

    const rows = wrapper.findAll('.pn-device')
    expect(rows).toHaveLength(2)
    expect(rows[0].get('.pn-device-name').text()).toBe('Chrome · Windows')
    // A device the browser never named still reads as something.
    expect(rows[1].get('.pn-device-name').text()).toBe('portal.settings.notifications.unnamed')
  })

  it('forgets the device of the row that was pressed', async () => {
    const wrapper = await tab({ devices: [{ id: 7, label: 'A phone' }] })

    await wrapper.get('.pn-forget').trigger('click')
    await flushPromises()

    expect(push.forget).toHaveBeenCalledWith(7)
    expect(push.refresh).toHaveBeenCalledTimes(2)
  })
})

describe('the actions', () => {
  it('reloads the list once this browser is registered', async () => {
    const wrapper = await tab()

    await wrapper.get('.pt-settings-btn--primary').trigger('click')
    await flushPromises()

    expect(push.enable).toHaveBeenCalledTimes(1)
    expect(push.loadDevices).toHaveBeenCalledTimes(2)
    expect(showToast).toHaveBeenCalledWith('portal.settings.notifications.on', 'ok')
  })

  it('says nothing and reloads nothing when the person refuses', async () => {
    push.enable.mockResolvedValueOnce(false)
    const wrapper = await tab()

    await wrapper.get('.pt-settings-btn--primary').trigger('click')
    await flushPromises()

    expect(push.loadDevices).toHaveBeenCalledTimes(1)
    expect(showToast).not.toHaveBeenCalled()
  })

  it.each(['browser', 'portal'])('says, and keeps saying, that the %s failed', async who => {
    const wrapper = await tab()
    push.enable.mockImplementationOnce(async () => {
      push.state.value = 'granted'
      push.failure.value = who
      return false
    })

    await wrapper.get('.pt-settings-btn--primary').trigger('click')
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toBe(
      `portal.settings.notifications.enableFailed.${who}`,
    )
    expect(push.loadDevices).toHaveBeenCalledTimes(1)
    expect(showToast).not.toHaveBeenCalled()
  })

  it('forgets the failure once this browser turns out to be held', async () => {
    push.failure.value = 'portal'
    const wrapper = await tab({ state: 'granted', registered: true })

    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('shows that it is on its way, and takes no other press meanwhile', async () => {
    const wrapper = await tab({ state: 'granted' })

    push.enabling.value = push.busy.value = true
    await flushPromises()

    const button = wrapper.get('.pn-actions button')
    expect(button.text()).toBe('portal.settings.notifications.enabling')
    expect(button.attributes('disabled')).toBeDefined()
    expect(wrapper.get('[role="status"]').text()).toBe('portal.settings.notifications.enablingHint')
  })

  it('tells how many devices the test reached', async () => {
    const wrapper = await tab({ registered: true })

    await wrapper.findAll('.pn-actions button')[0].trigger('click')
    await flushPromises()

    expect(push.sendTest).toHaveBeenCalledTimes(1)
    expect(showToast).toHaveBeenCalledWith('portal.settings.notifications.testSent', 'ok')
  })

  it('warns when the test reached nobody', async () => {
    push.sendTest.mockResolvedValueOnce({ reached: 0, gone: 1 })
    const wrapper = await tab({ registered: true })

    await wrapper.findAll('.pn-actions button')[0].trigger('click')
    await flushPromises()

    expect(showToast).toHaveBeenCalledWith('portal.settings.notifications.testNone', 'err')
  })
})
