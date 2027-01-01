/**
 * First-login wizard, the step that presents the progress: the viewer's own rank card,
 * what pays XP, the trophies and the month's leaderboard. The amounts are read from the
 * portal constants, never typed in a text, and the old duplicate card leaves the step
 * before it. Fictional member « Alice ».
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  member,
  openWizard,
  plain,
  resetBench,
  serverAnswers,
  walkTo,
} from './_onboardingWizardHarness'
import { MAX_LEVEL, PORTAL_XP_RATES } from '@/constants/portal'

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

const PROGRESS = 'Comment vous progressez'
const FEATURES = 'Ce que vous pouvez faire ici'

// French groups thousands with a narrow space: flatten every space to read a figure.
const rankCard = wrapper => plain(wrapper.get('.wz-rank').text()).replace(/\s/g, ' ')

const wrappers = []
async function stepOf(title, profile = member()) {
  serverAnswers({ verdicts: { Alice: { reason: 'current', available: true } } })
  const wrapper = await openWizard(profile)
  wrappers.push(wrapper)
  await vi.advanceTimersByTimeAsync(400)
  return walkTo(wrapper, title)
}

beforeEach(() => {
  resetBench()
  vi.useFakeTimers()
})
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.useRealTimers()
})

describe('PortalOnboardingWizard, the progress', () => {
  it('shows the viewer their own rank card, with the title their level carries', async () => {
    const wrapper = await stepOf(PROGRESS, member({ level: 12, xp: 8940 }))

    const card = rankCard(wrapper)
    expect(card).toContain('Niveau 12')
    // Level 12 wears « Passionné » (server title_for_level).
    expect(card).toContain('Passionné')
    // From the start of the level, as in the daily digest that follows and on the profile.
    expect(card).toContain('1 140 / 1 300 XP')
    expect(wrapper.get('.wz-rank .wz-av').classes()).toContain('wz-av--bronze')
  })

  it('reads the amounts from the portal constants, the day’s cap included', async () => {
    const wrapper = await stepOf(PROGRESS)

    const gains = wrapper.findAll('.wz-gain li').map(li => plain(li.text()))
    expect(gains).toHaveLength(4)
    expect(gains[0]).toContain(`+${PORTAL_XP_RATES.WATCH_PER_HOUR} XP par heure`)
    // A two-hour film: twice the hourly rate, derived rather than spelled out.
    expect(gains[0]).toContain(`rapporte ${PORTAL_XP_RATES.WATCH_PER_HOUR * 2} XP`)
    expect(gains[1]).toContain(`+${PORTAL_XP_RATES.REQUEST} XP par demande`)
    expect(gains[1]).toContain(`jusqu’à ${PORTAL_XP_RATES.REQUEST_DAILY_CAP} XP par jour`)
    expect(gains[3]).toBe(
      `+${PORTAL_XP_RATES.DAILY_VISIT} XP à votre première visite de la journée.`,
    )
  })

  it('tells the trophies and the month’s leaderboard apart, secrets included', async () => {
    const wrapper = await stepOf(PROGRESS)

    const blocks = wrapper.findAll('.wz-feat').map(block => plain(block.text()))
    expect(blocks).toHaveLength(3)
    expect(blocks[1]).toContain('Trophées')
    expect(blocks[1]).toContain('D’autres restent secrets')
    expect(blocks[2]).toContain('Classement du mois')
    expect(blocks[2]).toContain('Il repart à zéro chaque mois')
    expect(blocks[2]).toContain('Les profils privés n’y figurent pas')
  })

  it('promises no next level to a player who reached the last one', async () => {
    const wrapper = await stepOf(
      PROGRESS,
      member({ level: MAX_LEVEL, xp: 127500, tier: 'legendary' }),
    )

    const card = rankCard(wrapper)
    expect(card).toContain('Légende')
    expect(card).toContain('127 500 XP · niveau maximum')
    expect(card).not.toContain('/')
    expect(wrapper.get('.dd-bar-fill--level').attributes('style')).toBe('width: 100%;')
  })

  it('leaves the leaderboard card out of the step before it, which said a wrong rule', async () => {
    const wrapper = await stepOf(FEATURES)

    const cards = wrapper.findAll('.wz-feat').map(card => plain(card.text()))
    expect(cards).toHaveLength(8)
    expect(cards.join(' ')).not.toContain('Classement du mois')
    expect(cards.join(' ')).not.toContain('Regarder, noter, participer rapporte de l’XP')
  })
})
