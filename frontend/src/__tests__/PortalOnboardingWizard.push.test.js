/**
 * First-login wizard, the notifications step: turning them on for this device, what to be
 * told about, and what the recap says of it. Member « Alice », the device's side mocked.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { ref } from 'vue'
import {
  api,
  heading,
  member,
  next,
  openWizard,
  plain,
  resetBench,
  serverAnswers,
  walkTo,
} from './_onboardingWizardHarness'

vi.mock('@/composables/useApi', async importOriginal => {
  const { api } = await import('./_onboardingWizardSpies')
  return { ...(await importOriginal()), useApi: () => api }
})
vi.mock('@/composables/portal/usePortalAuth', async () => {
  const { auth } = await import('./_onboardingWizardSpies')
  return { usePortalAuth: () => auth }
})
vi.mock('@/composables/portal/usePortalLocale', async () => {
  const { applyPortalLocale } = await import('./_onboardingWizardSpies')
  return { usePortalLocale: () => ({ applyPortalLocale }) }
})
vi.mock('@/composables/useToast', async () => {
  const { showToast } = await import('./_onboardingWizardSpies')
  return { useToast: () => ({ showToast }) }
})

const device = {
  state: ref('default'),
  registered: ref(false),
  enabling: ref(false),
  failure: ref(null),
  instanceReady: ref(true),
  checkInstance: vi.fn(async () => true),
  refresh: vi.fn(async () => false),
  enable: vi.fn(),
}
vi.mock('@/composables/portal/usePushDevice', () => ({ usePushDevice: () => device }))

const STEP = 'Voulez-vous être prévenu ?'
const AFTER = 'Qu’aimez-vous regarder ?'
const DONE = 'C’est parti, Alice !'

const wrappers = []

async function step({ state = 'default', registered = false, instanceReady = true } = {}) {
  device.state.value = state
  device.registered.value = registered
  device.instanceReady.value = instanceReady
  device.enabling.value = false
  device.failure.value = null
  serverAnswers({ verdicts: { Alice: { reason: 'current', available: true } } })
  const wrapper = await openWizard(member())
  wrappers.push(wrapper)
  await vi.advanceTimersByTimeAsync(400)
  return walkTo(wrapper, STEP)
}

/** The browser's answer to the question, and whether the portal then took the device. */
function answers(state, registered = false) {
  device.enable.mockImplementation(async () => {
    device.state.value = state
    device.registered.value = registered
    return registered
  })
}

async function ask(wrapper) {
  await wrapper.get('.wz-ask').trigger('click')
  await flushPromises()
}

const recap = wrapper =>
  wrapper
    .findAll('.wz-rrow')
    .find(row => row.get('.wz-rl').text() === 'Notifications')
    .get('.wz-rv')
    .text()

beforeEach(() => {
  resetBench()
  vi.useFakeTimers()
  device.enable.mockReset()
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.useRealTimers()
})

describe('turning the notifications on in the wizard', () => {
  it('says so once the portal holds this device, then goes on without a word', async () => {
    answers('granted', true)
    const wrapper = await step()

    await ask(wrapper)

    expect(wrapper.get('.wz-note--ok').text()).toBe('Notifications activées sur cet appareil.')
    await next(wrapper)
    expect(heading(wrapper)).toBe(AFTER)
    await walkTo(wrapper, DONE)
    expect(recap(wrapper)).toBe('Activées sur cet appareil')
  })

  it('does not take the browser’s word for the portal’s', async () => {
    // Allowed here by whoever used this browser before.
    const wrapper = await step({ state: 'granted' })

    expect(wrapper.find('.wz-note--ok').exists()).toBe(false)
    expect(wrapper.find('.wz-ask').exists()).toBe(true)
  })

  it.each([
    ['browser', 'Votre navigateur n’a pas réussi à activer les notifications.'],
    ['portal', 'Le portail n’a pas répondu.'],
  ])('says it was the %s that failed, and lets the person go on', async (who, reason) => {
    device.enable.mockImplementation(async () => {
      device.state.value = 'granted'
      device.failure.value = who
      return false
    })
    const wrapper = await step()

    await ask(wrapper)

    expect(wrapper.get('[role="alert"].wz-msg--err').text()).toContain(reason)
    expect(wrapper.find('.wz-note--ok').exists()).toBe(false)
    await next(wrapper)
    await wrapper.findAll('.wz-confirm .wz-ghost').at(-1).trigger('click')
    expect(heading(wrapper)).toBe(AFTER)
    await walkTo(wrapper, DONE)
    expect(recap(wrapper)).toBe('Désactivées sur cet appareil')
  })

  it('shows that it is on its way, and takes no other press meanwhile', async () => {
    let finish
    device.enable.mockImplementation(() => {
      device.state.value = 'granted'
      device.enabling.value = true
      return new Promise(resolve => {
        finish = () => {
          device.enabling.value = false
          device.registered.value = true
          resolve(true)
        }
      })
    })
    const wrapper = await step()

    await ask(wrapper)

    const button = wrapper.get('.wz-ask')
    expect(button.text()).toBe('Activation en cours…')
    expect(button.attributes('disabled')).toBeDefined()
    expect(wrapper.get('.wz-msg[role="status"]').text()).toContain('une demi-minute')

    finish()
    await flushPromises()
    expect(wrapper.find('.wz-note--ok').exists()).toBe(true)
    expect(wrapper.find('.wz-msg').exists()).toBe(false)
  })

  it('lets the person go on while it is on its way, without « are you sure? »', async () => {
    const wrapper = await step({ state: 'granted' })
    device.enabling.value = true

    await next(wrapper)

    expect(heading(wrapper)).toBe(AFTER)
    await walkTo(wrapper, DONE)
    expect(recap(wrapper)).toBe('Activation en cours…')
    device.enabling.value = false
    device.registered.value = true
    await flushPromises()
    expect(recap(wrapper)).toBe('Activées sur cet appareil')
  })

  it('puts « are you sure? » away while it tries again', async () => {
    const wrapper = await step()
    await next(wrapper)
    expect(wrapper.find('.wz-confirm').exists()).toBe(true)

    device.enabling.value = true
    await flushPromises()

    expect(wrapper.find('.wz-confirm').exists()).toBe(false)
  })

  it('offers no other try once the browser refused for good', async () => {
    answers('denied')
    const wrapper = await step()

    await ask(wrapper)

    expect(wrapper.find('.wz-ask').exists()).toBe(false)
    expect(wrapper.get('.wz-confirm').text()).not.toContain('Réessayer')
    expect(wrapper.text()).toContain('Votre navigateur bloque les notifications de ce site.')
  })
})

describe('going on without them', () => {
  it('asks « are you sure? » first, and says what is lost', async () => {
    const wrapper = await step()

    await next(wrapper)

    expect(heading(wrapper)).toBe(STEP)
    const confirm = wrapper.get('.wz-confirm')
    expect(plain(confirm.text())).toContain('Êtes-vous sûr ?')
    expect(confirm.text()).toContain('Réessayer')
    // Read once, through the focus, with its reason: no alert announcing it again.
    const title = confirm.get('.wz-confirm-t')
    expect(document.activeElement).toBe(title.element)
    const reason = confirm.get(`[id="${title.attributes('aria-describedby')}"]`).text()
    // The bell keeps telling: only this device stays silent.
    expect(reason).toContain('sur cet appareil')
    expect(reason).toContain('la cloche')
    expect(confirm.attributes('role')).toBeUndefined()

    await confirm.findAll('.wz-ghost').at(-1).trigger('click')
    expect(heading(wrapper)).toBe(AFTER)
  })

  it.each([
    ['unsupported', { state: 'unsupported' }, 'Sur iPhone ou iPad, ajoutez d’abord le portail'],
    ['insecure', { state: 'insecure' }, 'adresse sécurisée (https)'],
    ['off for everybody', { state: 'granted', instanceReady: false }, 'coupées sur ce serveur'],
  ])('explains them %s, and asks nothing', async (_label, where, reason) => {
    const wrapper = await step(where)

    expect(wrapper.text()).toContain(reason)
    expect(wrapper.find('.wz-ask').exists()).toBe(false)
    await next(wrapper)
    expect(heading(wrapper)).toBe(AFTER)
    await walkTo(wrapper, DONE)
    expect(recap(wrapper)).toBe('Non disponibles sur cet appareil')
  })
})

describe('what to be told about', () => {
  it.each([
    ['not asked yet', { state: 'default' }],
    ['on', { state: 'granted', registered: true }],
    ['refused', { state: 'denied' }],
    ['impossible', { state: 'insecure' }],
  ])('is chosen there whatever this device allows: %s', async (_label, where) => {
    const wrapper = await step(where)

    expect(wrapper.get('h2.wz-ft').text()).toBe('Ce qui vous prévient')
    expect(wrapper.get('h3 .nch-name').text()).toBe('Vos demandes')
    // The bell rings by these choices too, and Settings is where to find them again.
    expect(wrapper.text()).toContain('dans vos Paramètres, onglet Notifications.')
  })

  it('is saved at once, as in the settings, before the last button', async () => {
    const wrapper = await step()

    await wrapper.get('.nch-box').setValue(false)
    await flushPromises()

    expect(api.apiPatch).toHaveBeenCalledExactlyOnceWith('/api/portal/notification-settings', {
      situations: { request_approved: false },
    })
  })
})
