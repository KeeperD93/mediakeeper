/** The « Trophy unlocked! » window: what it says, and to whom. */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import i18n from '@/i18n'

const logic = { card: ref(null), held: ref(false), open: vi.fn(), close: vi.fn() }
vi.mock('@/composables/portal/useTrophyWindow', () => ({ useTrophyWindow: () => logic }))

import TrophyUnlockWindow from '@/components/portal/TrophyUnlockWindow.vue'

let wrapper
const translate = (...args) => i18n.global.t(...args)

async function show(card, locale = 'fr') {
  i18n.global.locale.value = locale
  logic.card.value = null
  wrapper = mount(TrophyUnlockWindow, {
    attachTo: document.body,
    props: { ready: true },
    global: { mocks: { $t: translate } },
  })
  const region = wrapper.get('[role="status"]')
  expect(region.text()).toBe('')
  logic.card.value = card
  await nextTick()
  return region
}
const NIGHT_OWL = { id: 'secret_night_owl', icon: 'Moon', xp: 40 }

describe('TrophyUnlockWindow.vue', () => {
  afterEach(() => {
    wrapper.unmount()
    document.querySelectorAll('.pt-nav, .pt-dpb').forEach(strip => strip.remove())
    logic.held.value = false
    logic.open.mockReset()
    logic.close.mockReset()
  })

  it('comes into a region that was already there, for a screen reader to read it', async () => {
    const name_key = 'portal.achievements.secretNightOwl'
    expect(i18n.global.te(name_key, 'fr')).toBe(true)

    const region = await show({ trophy: { ...NIGHT_OWL, name_key } })

    // The name of a secret too: its winner has it.
    expect(region.get('.tw-open').text()).toBe(`Trophée débloqué !${i18n.global.t(name_key)}+40 XP`)
    expect(region.find('.tw-confetti').attributes('aria-hidden')).toBe('true')
  })

  it('says nothing of XP for a trophy that paid none', async () => {
    const name_key = 'portal.achievements.secretNightOwl'

    const region = await show({ trophy: { ...NIGHT_OWL, name_key, xp: 0 } })

    expect(region.get('.tw-open').text()).toBe(`Trophée débloqué !${i18n.global.t(name_key)}`)
  })

  it.each([
    ['fr', 1, 'et 1 autre trophée'],
    ['fr', 37, 'et 37 autres trophées'],
    ['en', 1, 'and 1 other trophy'],
    ['en', 37, 'and 37 other trophies'],
  ])('says in %s how many others there are: %i', async (locale, others, text) => {
    const region = await show({ others }, locale)
    expect(region.get('.tw-name').text()).toBe(text)
    expect(region.get('.tw-more').text()).toBe(i18n.global.t('portal.trophyWindow.seeAll'))
  })

  it('opens from its body, and closes from its own button alone', async () => {
    const region = await show({ others: 2 })

    await region.get('.tw-open').trigger('click')
    expect(logic.open).toHaveBeenCalledOnce()
    expect(logic.close).not.toHaveBeenCalled()

    await region.get(`button[aria-label="${i18n.global.t('common.close')}"]`).trigger('click')
    expect(logic.close).toHaveBeenCalledOnce()
    expect(logic.open).toHaveBeenCalledOnce()
  })

  it.each(['.tw-open', '.tw-close'])(
    'hands the keyboard over to the page as %s takes the card away',
    async button => {
      const main = document.body.appendChild(document.createElement('main'))
      Object.assign(main, { id: 'main-content', tabIndex: -1 })
      const region = await show({ others: 2 })
      region.get(button).element.focus()

      await region.get(button).trigger('click')

      expect(document.activeElement).toBe(main)
      main.remove()
    },
  )

  it('moves no focus when the tap gave its button none, as in Safari', async () => {
    const field = document.body.appendChild(document.createElement('input'))
    const main = document.body.appendChild(document.createElement('main'))
    Object.assign(main, { id: 'main-content', tabIndex: -1 })
    const region = await show({ others: 2 })
    field.focus()

    await region.get('.tw-close').trigger('click')

    expect(document.activeElement).toBe(field)
    field.remove()
    main.remove()
  })

  it('stays as long as the pointer or the keyboard is on it', async () => {
    const region = await show({ others: 2 })
    const card = region.get('.tw-card')

    await card.trigger('pointerenter')
    expect(logic.held.value).toBe(true)
    await card.trigger('pointerleave')
    expect(logic.held.value).toBe(false)

    region.get('.tw-open').element.focus()
    expect(logic.held.value).toBe(true)
    region.get('.tw-close').element.focus()
    expect(logic.held.value).toBe(true)
    region.get('.tw-close').element.blur()
    expect(logic.held.value).toBe(false)
  })

  it('takes neither the focus nor the page', async () => {
    const field = document.body.appendChild(document.createElement('input'))
    field.focus()
    await show({ others: 2 })
    expect(document.activeElement).toBe(field)
    field.remove()
  })

  it('stands under the top bar and the strip below it', async () => {
    for (const [name, bottom] of [
      ['pt-nav', 71],
      ['pt-dpb', 104.4],
    ]) {
      const strip = document.body.appendChild(document.createElement('div'))
      strip.className = name
      strip.getBoundingClientRect = () => ({ bottom })
    }
    const region = await show({ others: 2 })
    expect(region.element.style.getPropertyValue('--tw-top')).toBe('104px')

    // The phone turned: the bar is lower, and the strip fits on one line.
    document.querySelector('.pt-nav').getBoundingClientRect = () => ({ bottom: 56 })
    document.querySelector('.pt-dpb').getBoundingClientRect = () => ({ bottom: 88 })
    window.dispatchEvent(new Event('resize'))
    await nextTick()
    expect(region.element.style.getPropertyValue('--tw-top')).toBe('88px')
  })
})
