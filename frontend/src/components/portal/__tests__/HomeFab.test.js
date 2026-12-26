import { describe, it, expect, vi, beforeEach } from 'vitest'
import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'

import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const chat = vi.hoisted(() => ({}))
vi.mock('@/composables/portal/usePortalChat', () => ({ usePortalChat: () => chat }))

const auth = vi.hoisted(() => ({ profile: { value: null } }))
vi.mock('@/composables/portal/usePortalAuth', () => ({ usePortalAuth: () => auth }))

const router = vi.hoisted(() => ({ route: { query: {} }, replace: vi.fn() }))
vi.mock('vue-router', () => ({
  useRoute: () => router.route,
  useRouter: () => ({ replace: router.replace }),
}))

import HomeFab from '@/components/portal/HomeFab.vue'

// The real translations, plural forms included.
function mountFab(locale = 'en', options = {}) {
  const i18n = createI18n({ legacy: false, locale, messages: { en, fr } })
  return mount(HomeFab, {
    ...options,
    global: {
      plugins: [i18n],
      mocks: { $t: i18n.global.t },
      stubs: { ChatPanel: true, EventCreateModal: true },
    },
  })
}
const names = w => w.findAll('.pt-fab-btn').map(one => one.attributes('aria-label'))
const entry = (w, name) => w.find(`.pt-fab-btn[aria-label="${name}"]`)

describe('HomeFab', () => {
  beforeEach(() => {
    chat.unreadCount = ref(0)
    chat.markRead = vi.fn()
    auth.profile.value = { chat_enabled: true }
    router.route = { path: '/portal', query: {}, hash: '' }
  })

  it('opens the chat, read, when the address asks for it', () => {
    router.route.query = { open: 'chat' }

    const w = mountFab()

    expect(w.findComponent({ name: 'ChatPanel' }).exists()).toBe(true)
    expect(chat.markRead).toHaveBeenCalledOnce()
    expect(router.replace).toHaveBeenCalledWith({ path: '/portal', query: {}, hash: '' })
  })

  it.each([
    [
      'fr',
      [
        ['Chat', 'Discuter avec les autres membres'],
        ['Surprise !', 'Un titre tiré au sort pour vous'],
        ['Soirée ciné', 'Planifier un film à plusieurs'],
      ],
    ],
    [
      'en',
      [
        ['Chat', 'Talk with the other members'],
        ['Surprise me!', 'A title drawn at random for you'],
        ['Movie night', 'Plan a movie together'],
      ],
    ],
  ])('names each thing it holds, and says what it is for (%s)', async (locale, told) => {
    const w = mountFab(locale)
    await w.find('.pt-fab-main').trigger('click')

    expect(
      w.findAll('.pt-fab-btn').map(one => [one.get('b').text(), one.get('small').text()]),
    ).toEqual(told)
    for (const one of w.findAll('.pt-fab-btn'))
      expect(one.get('small').attributes('id')).toBe(one.attributes('aria-describedby'))
  })

  it('leaves the chat out for whoever has none', async () => {
    auth.profile.value = { chat_enabled: false }
    const w = mountFab()
    await w.find('.pt-fab-main').trigger('click')

    expect(names(w)).toEqual(['Surprise me!', 'Movie night'])
  })

  it('closes on Escape, and gives the keyboard back to its button', async () => {
    const w = mountFab('en', { attachTo: document.body })
    await w.find('.pt-fab-main').trigger('click')

    await entry(w, 'Surprise me!').trigger('keydown', { key: 'Escape' })

    expect(w.find('.pt-fab-main').attributes('aria-expanded')).toBe('false')
    expect(document.activeElement).toBe(w.find('.pt-fab-main').element)
    w.unmount()
  })

  it('never disables a sub-button', async () => {
    const w = mountFab()
    await w.find('.pt-fab-main').trigger('click')

    const subButtons = w.findAll('.pt-fab-btn')
    expect(subButtons.length).toBeGreaterThan(0)
    for (const b of subButtons) {
      expect(b.attributes('disabled')).toBeUndefined()
      expect(b.attributes('aria-disabled')).not.toBe('true')
    }
  })

  it('gives the main toggle a translated accessible name', () => {
    const main = mountFab('fr').find('.pt-fab-main')
    expect(main.attributes('aria-label')).toBe('Actions rapides')
  })

  it.each([
    ['en', 0, 'Quick actions'],
    ['en', 1, 'Quick actions, 1 unread message'],
    ['en', 3, 'Quick actions, 3 unread messages'],
    ['fr', 0, 'Actions rapides'],
    ['fr', 1, 'Actions rapides, 1 message non lu'],
    ['fr', 3, 'Actions rapides, 3 messages non lus'],
  ])('names the collapsed toggle with the unread count (%s, %i)', (locale, unread, name) => {
    chat.unreadCount = ref(unread)
    const main = mountFab(locale).find('.pt-fab-main')
    expect(main.attributes('aria-label')).toBe(name)
    expect(main.find('.pt-fab-badge').exists()).toBe(unread > 0)
  })

  it('drops the count from the name once open, with the badge', async () => {
    chat.unreadCount = ref(3)
    const w = mountFab('en')
    await w.find('.pt-fab-main').trigger('click')

    const main = w.find('.pt-fab-main')
    expect(main.attributes('aria-label')).toBe('Quick actions')
    expect(main.find('.pt-fab-badge').exists()).toBe(false)
  })

  it.each([
    ['en', 0, 'Chat'],
    ['en', 1, 'Chat, 1 unread message'],
    ['en', 3, 'Chat, 3 unread messages'],
    ['fr', 1, 'Chat, 1 message non lu'],
    ['fr', 3, 'Chat, 3 messages non lus'],
  ])('names the chat sub-button with the unread count (%s, %i)', async (locale, unread, name) => {
    chat.unreadCount = ref(unread)
    const w = mountFab(locale)
    await w.find('.pt-fab-main').trigger('click')

    const chatButton = w.find('.pt-fab-btn')
    expect(chatButton.attributes('aria-label')).toBe(name)
    expect(chatButton.find('.pt-fab-badge').exists()).toBe(unread > 0)
  })

  it('takes the keyboard back once the new movie night window closes', async () => {
    const w = mountFab('en', { attachTo: document.body })
    await w.find('.pt-fab-main').trigger('click')
    await entry(w, 'Movie night').trigger('click')

    await w.findComponent({ name: 'EventCreateModal' }).vm.$emit('close')
    await flushPromises()

    expect(w.findComponent({ name: 'EventCreateModal' }).exists()).toBe(false)
    expect(document.activeElement).toBe(w.find('.pt-fab-main').element)
    w.unmount()
  })

  it('puts its entries after the button, so Tab reaches them', async () => {
    const w = mountFab()
    await w.find('.pt-fab-main').trigger('click')

    const order = w.findAll('button').map(one => one.attributes('aria-label'))
    expect(order).toEqual(['Quick actions', 'Chat', 'Surprise me!', 'Movie night'])
  })

  it('reflects the open state in aria-expanded', async () => {
    const w = mountFab()
    // Re-query after each click: the global Teleport stub re-creates the button.
    const main = () => w.find('.pt-fab-main')
    expect(main().attributes('aria-expanded')).toBe('false')

    await main().trigger('click')
    expect(main().attributes('aria-expanded')).toBe('true')
    expect(w.findAll('.pt-fab-btn').length).toBeGreaterThan(0)

    await main().trigger('click')
    expect(main().attributes('aria-expanded')).toBe('false')
    expect(w.findAll('.pt-fab-btn')).toHaveLength(0)
  })

  it('points aria-controls at the sub-button container', () => {
    const w = mountFab()
    const controls = w.find('.pt-fab-main').attributes('aria-controls')
    expect(controls).toBeTruthy()
    expect(w.find('.pt-fab-sub').attributes('id')).toBe(controls)
  })

  describe('pointed at after the welcome tour', () => {
    const FR = 'Le chat, la Surprise et les soirées ciné sont ici.'

    it('says what the button holds, chat left out for whoever has none', () => {
      expect(mountFab('fr').find('.pt-fab-hint').exists()).toBe(false)
      expect(
        mountFab('fr', { props: { hint: true } })
          .get('[role="status"]')
          .text(),
      ).toBe(FR)

      auth.profile.value = { chat_enabled: false }
      const w = mountFab('fr', { props: { hint: true } })
      expect(w.get('.pt-fab-hint').text()).toBe('La Surprise et les soirées ciné sont ici.')
    })

    it.each([
      ['the button', w => w.find('.pt-fab-main').trigger('click')],
      ['the bubble itself', w => w.find('.pt-fab-hint').trigger('click')],
      ['anywhere else', () => document.body.click()],
    ])('is seen once, whatever is clicked: %s', async (_, click) => {
      const w = mountFab('fr', { props: { hint: true }, attachTo: document.body })

      await click(w)

      expect(w.emitted('hint-seen')).toHaveLength(1)
      w.unmount()
    })
  })
})
