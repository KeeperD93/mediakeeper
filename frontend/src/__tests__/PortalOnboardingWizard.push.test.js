/**
 * First-login wizard, the notifications step: allowing them hands this device
 * over, and the step says where to come back to change that. Member « Alice ».
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import {
  member,
  next,
  openWizard,
  resetBench,
  serverAnswers,
  walkTo,
} from './_onboardingWizardHarness'

vi.mock('@/composables/useApi', async () => {
  const { api } = await import('./_onboardingWizardSpies')
  return { useApi: () => api }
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

const registerCurrentDevice = vi.fn(async () => true)
vi.mock('@/composables/portal/usePushDevice', () => ({
  usePushDevice: () => ({ registerCurrentDevice }),
}))

const STEP_TITLE = 'Voulez-vous être prévenu ?'
const LATER =
  'Vous pourrez revenir sur ces choix à tout moment dans vos Paramètres, onglet Notifications.'

const wrappers = []

function browser(permission, answer = permission) {
  const Notification = { permission, requestPermission: vi.fn() }
  Notification.requestPermission.mockImplementation(async () => {
    Notification.permission = answer
    return answer
  })
  vi.stubGlobal('Notification', Notification)
  vi.stubGlobal('isSecureContext', true)
  return Notification
}

async function step() {
  serverAnswers({ verdicts: { Alice: { reason: 'current', available: true } } })
  const wrapper = await openWizard(member())
  wrappers.push(wrapper)
  await vi.advanceTimersByTimeAsync(400)
  return walkTo(wrapper, STEP_TITLE)
}

beforeEach(() => {
  resetBench()
  vi.useFakeTimers()
  registerCurrentDevice.mockClear()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('allowing the notifications in the wizard', () => {
  it('hands this device over once the browser allowed them', async () => {
    browser('default', 'granted')
    const wrapper = await step()

    await wrapper.get('.wz-ask').trigger('click')
    await flushPromises()

    expect(registerCurrentDevice).toHaveBeenCalledTimes(1)
  })

  it('hands nothing over when the person refuses', async () => {
    browser('default', 'denied')
    const wrapper = await step()

    await wrapper.get('.wz-ask').trigger('click')
    await flushPromises()

    expect(registerCurrentDevice).not.toHaveBeenCalled()
  })

  it('goes on with the wizard even when handing the device over fails', async () => {
    browser('default', 'granted')
    registerCurrentDevice.mockRejectedValueOnce(new Error('network'))
    const wrapper = await step()

    await wrapper.get('.wz-ask').trigger('click')
    await flushPromises()

    // The step still reads as allowed, and « next » still moves on.
    expect(wrapper.get('.wz-note--ok').exists()).toBe(true)
    await next(wrapper)
    expect(wrapper.text()).not.toContain(STEP_TITLE)
  })
})

describe('what the step says about coming back', () => {
  it.each([
    ['not asked yet', 'default'],
    ['allowed', 'granted'],
    ['refused', 'denied'],
  ])('points at the settings when the browser is %s', async (_label, permission) => {
    browser(permission)
    const wrapper = await step()

    expect(wrapper.text()).toContain(LATER)
  })

  it('points at the settings even where notifications are impossible', async () => {
    browser('default')
    vi.stubGlobal('isSecureContext', false)
    const wrapper = await step()

    expect(wrapper.text()).toContain(LATER)
  })
})
