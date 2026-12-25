/**
 * First-login wizard, the name of an administrator: the one stored for them, which nobody
 * sees before they keep it, or one that was taken back. Fictional administrator « olivia »,
 * answers of the server faked.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { USER_ROLE } from '@/constants/auth'
import { WIZARD_MODE } from '@/constants/portalOnboarding'
import {
  api,
  heading,
  member,
  next,
  nextButton,
  openWizard,
  plain,
  resetBench,
  serverAnswers,
  typeName,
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

const ADMIN = { role: USER_ROLE.ADMIN, display_name: 'olivia', display_name_must_set: true }
/** Someone past the tour, asked for the name alone. */
const alone = profile => member({ ...profile, onboarding_pending: false })
const wrappers = []
const open = async (...args) => {
  const wrapper = await openWizard(...args)
  wrappers.push(wrapper)
  await vi.advanceTimersByTimeAsync(400)
  await flushPromises()
  return wrapper
}
const openOnName = async profile => {
  const wrapper = await open(profile)
  await next(wrapper)
  return wrapper
}
const input = wrapper => wrapper.get('.wz-input')
const message = wrapper => plain(wrapper.get('.wz-msg').text())
const sub = wrapper => plain(wrapper.get('.dd-sub').text())
const isOff = button => button.attributes('disabled') !== undefined
/** What a screen reader adds to the title of the step, once the focus lands on it. */
const spokenWithTitle = wrapper => {
  const id = wrapper.get('h1').attributes('aria-describedby')
  return plain(wrapper.get(`[id="${id}"]`).text())
}
/** What a screen reader calls the window. */
const spokenTitle = wrapper => {
  const id = wrapper.get('[role="dialog"]').attributes('aria-labelledby')
  return plain(wrapper.get(`#${id}`).text())
}

beforeEach(() => {
  resetBench()
  vi.useFakeTimers()
})
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.useRealTimers()
})

describe('PortalOnboardingWizard, an administrator who never confirmed their name', () => {
  const FREE = { reason: 'free', available: true }
  const SUB =
    'C’est le nom que verront les autres membres. Gardez « olivia » d’un clic, ou prenez-en un autre : en attendant, ils voient un pseudo provisoire tiré au hasard.'
  const SUB_REFUSED =
    'C’est le nom que verront les autres membres. En attendant, ils voient un pseudo provisoire tiré au hasard : choisissez le vôtre.'

  it('finds the name filled in, and saves it once kept', async () => {
    serverAnswers({ verdicts: { olivia: FREE } })
    api.apiPost.mockResolvedValue(member({ onboarding_pending: false }))
    const wrapper = await openOnName(member(ADMIN))

    expect(input(wrapper).element.value).toBe('olivia')
    expect(sub(wrapper)).toBe(SUB)
    expect(message(wrapper)).toBe('Disponible')
    expect(nextButton(wrapper).text()).toBe('Garder ce pseudo')

    await walkTo(wrapper, 'C’est parti, olivia !')
    await next(wrapper)
    expect(api.apiPost).toHaveBeenCalledWith(
      '/api/portal/profiles/me/onboarding',
      expect.objectContaining({ display_name: 'olivia' }),
    )
  })

  it('is told when the name offered is the one they sign in with, unless it is refused', async () => {
    const signInName = { ...ADMIN, display_name_is_sign_in_name: true }
    serverAnswers({ verdicts: { olivia: FREE } })
    const offered = await openOnName(member(signInName))
    expect(sub(offered)).toBe(
      '« olivia » est aussi votre nom de connexion : si vous le gardez, tous les membres le verront. Gardez-le d’un clic, ou prenez-en un autre.',
    )

    serverAnswers({ verdicts: { olivia: { reason: 'taken', available: false } } })
    const refused = await openOnName(member(signInName))
    expect(sub(refused)).toBe(SUB_REFUSED)
  })

  it('is told once: by the sentence of the name filled in, under the field for another', async () => {
    const told = { ...FREE, exposes_sign_in_name: true }
    serverAnswers({ verdicts: { olivia: told, OLIVIA: told } })
    const wrapper = await openOnName(member({ ...ADMIN, display_name_is_sign_in_name: true }))
    expect(sub(wrapper)).toContain('est aussi votre nom de connexion')
    expect(message(wrapper)).toBe('Disponible')

    await typeName(wrapper, 'OLIVIA')
    expect(message(wrapper)).toContain('C’est aussi votre nom de connexion')
  })

  it.each([
    ['in the tour, where the name is already judged', openOnName, {}],
    ['alone', profile => open(profile, WIZARD_MODE.RESET), { onboarding_pending: false }],
  ])('hears it with the title of the step, %s', async (_where, reach, past) => {
    serverAnswers({ verdicts: { olivia: FREE } })
    const wrapper = await reach(member({ ...ADMIN, ...past, display_name_is_sign_in_name: true }))

    expect(document.activeElement).toBe(wrapper.get('h1').element)
    expect(spokenWithTitle(wrapper)).toContain('est aussi votre nom de connexion')
  })

  it('is asked the name alone once past the tour, in words that speak of no reset', async () => {
    serverAnswers({ verdicts: { olivia: FREE, Alice: FREE } })
    api.apiPut.mockResolvedValue(member({ onboarding_pending: false }))
    const wrapper = await open(alone(ADMIN), WIZARD_MODE.RESET)

    expect(heading(wrapper)).toBe('Comment devons-nous vous appeler ?')
    expect(spokenTitle(wrapper)).toBe('Comment devons-nous vous appeler ?')
    expect(sub(wrapper)).toBe(SUB)
    expect(wrapper.find('.wz-note:not(.wz-note--warn)').exists()).toBe(false)
    expect(nextButton(wrapper).text()).toBe('Garder ce pseudo')

    await typeName(wrapper, 'Alice')
    expect(nextButton(wrapper).text()).toBe('Confirmer et continuer')
    await typeName(wrapper, '')
    expect(input(wrapper).attributes('placeholder')).toBe('Votre pseudo')
    await typeName(wrapper, 'olivia')
    await next(wrapper)
    expect(api.apiPut).toHaveBeenCalledWith('/api/portal/profiles/me', { display_name: 'olivia' })
    expect(wrapper.emitted('done')).toHaveLength(1)
  })

  it('reads that another account holds the name, with free ones', async () => {
    const taken = { reason: 'taken', available: false, suggestions: ['olivia2'] }
    serverAnswers({ verdicts: { olivia: taken } })
    const wrapper = await openOnName(member(ADMIN))

    expect(message(wrapper)).toBe('Déjà utilisé par un autre membre.')
    expect(wrapper.get('.wz-chip').text()).toBe('olivia2')
    expect(isOff(nextButton(wrapper))).toBe(true)
  })

  it.each(['taken', 'too_short', 'generated'])(
    'is never offered to keep a name the server refuses as %s, whatever they type next',
    async reason => {
      serverAnswers({ verdicts: { olivia: { reason, available: false }, Alice: FREE } })
      const wrapper = await openOnName(member(ADMIN))
      expect(sub(wrapper)).toBe(SUB_REFUSED)

      await typeName(wrapper, 'Alice')
      expect(sub(wrapper)).toBe(SUB_REFUSED)
    },
  )

  it('is offered nothing before the server answers, nor when it does not', async () => {
    api.apiGet.mockRejectedValue(new Error('no answer'))
    const wrapper = await openWizard(alone(ADMIN), WIZARD_MODE.RESET)
    wrappers.push(wrapper)
    expect(sub(wrapper)).toBe(SUB_REFUSED)
    await vi.advanceTimersByTimeAsync(400)
    await flushPromises()
    expect(sub(wrapper)).toBe(SUB_REFUSED)

    serverAnswers({ verdicts: { olivia: FREE } })
    await wrapper.get('.wz-msg .wz-link').trigger('click')
    await vi.advanceTimersByTimeAsync(400)
    await flushPromises()
    expect(sub(wrapper)).toBe(SUB)
    // It came after the title was read: announced by itself.
    expect(wrapper.get('.dd-sub').attributes('aria-live')).toBe('polite')
  })

  it('keeps the offer while they type a name the server refuses', async () => {
    const reserved = { reason: 'reserved', available: false }
    serverAnswers({ verdicts: { olivia: FREE, Support: reserved } })
    const wrapper = await openOnName(member(ADMIN))

    await typeName(wrapper, 'Support')
    expect(sub(wrapper)).toBe(SUB)
  })

  it('is no longer offered the name once the save refuses it', async () => {
    serverAnswers({ verdicts: { olivia: FREE } })
    api.apiPut.mockRejectedValueOnce(new Error('display_name_generated'))
    const wrapper = await open(alone(ADMIN), WIZARD_MODE.RESET)
    expect(sub(wrapper)).toBe(SUB)

    await next(wrapper)
    expect(sub(wrapper)).toBe(SUB_REFUSED)
    expect(wrapper.emitted('done')).toBeUndefined()
  })
})

describe('PortalOnboardingWizard, a name taken back', () => {
  const TOLD = 'Votre pseudo « olivia » a été réinitialisé.'
  const RESET = { ...ADMIN, display_name_changed_at: '2026-10-02T10:00:00Z' }

  it('is not offered again in the tour to the administrator it was reset for', async () => {
    serverAnswers()
    const wrapper = await openOnName(member(RESET))

    expect(input(wrapper).element.value).toBe('')
    expect(sub(wrapper)).toContain(TOLD)
    expect(isOff(nextButton(wrapper))).toBe(true)
  })

  // The role took the second one back, without a date: a member cannot keep it.
  it.each([
    ['an administrator, by a reset', RESET],
    ['a former administrator, with the role', { ...ADMIN, role: 'viewer' }],
  ])('is not offered again to %s, asked for the name alone', async (_who, profile) => {
    serverAnswers()
    const wrapper = await open(alone(profile), WIZARD_MODE.RESET)

    expect(heading(wrapper)).toBe('Choisissez un nouveau pseudo')
    expect(spokenTitle(wrapper)).toBe('Choisir un nouveau pseudo')
    expect(sub(wrapper)).toContain(TOLD)
    expect(input(wrapper).element.value).toBe('')
    expect(input(wrapper).attributes('placeholder')).toBe('Votre nouveau pseudo')
    expect(isOff(nextButton(wrapper))).toBe(true)
  })
})
