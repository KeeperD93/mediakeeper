import { describe, it, expect, vi, beforeEach } from 'vitest'
import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'

import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const chat = vi.hoisted(() => ({}))
vi.mock('@/composables/portal/usePortalChat', () => ({ usePortalChat: () => chat }))

vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: { value: { chat_enabled: true } } }),
}))

const router = vi.hoisted(() => ({ route: { query: {} }, replace: vi.fn() }))
vi.mock('vue-router', () => ({
  useRoute: () => router.route,
  useRouter: () => ({ replace: router.replace }),
}))

import HomeFab from '@/components/portal/HomeFab.vue'

// Pass a locale to use the real translations (plural forms included).
function mountFab(locale, options = {}) {
  const mocks = locale
    ? { $t: createI18n({ legacy: false, locale, messages: { en, fr } }).global.t }
    : {}
  return mount(HomeFab, {
    ...options,
    global: {
      mocks,
      stubs: {
        ChatPanel: true,
        EventCreateModal: true,
        'transition-group': { template: '<div><slot /></div>' },
      },
    },
  })
}

describe('HomeFab', () => {
  beforeEach(() => {
    chat.unreadCount = ref(0)
    chat.markRead = vi.fn()
    router.route = { path: '/portal', query: {}, hash: '' }
  })

  it('opens the chat, read, when the address asks for it', () => {
    router.route.query = { open: 'chat' }

    const w = mountFab()

    expect(w.findComponent({ name: 'ChatPanel' }).exists()).toBe(true)
    expect(chat.markRead).toHaveBeenCalledOnce()
    expect(router.replace).toHaveBeenCalledWith({ path: '/portal', query: {}, hash: '' })
  })

  it('does not render a Promotion sub-button when expanded', async () => {
    const w = mountFab()
    await w.find('.pt-fab-main').trigger('click')

    const titles = w.findAll('button').map(b => b.attributes('title') || '')
    expect(titles.some(t => t.includes('portal.promotion'))).toBe(false)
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
    const main = mountFab().find('.pt-fab-main')
    expect(main.attributes('aria-label')).toBe('portal.nav.quickActions')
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

    const chatButton = w.find('.pt-fab-btn[title="Chat"]')
    expect(chatButton.attributes('aria-label')).toBe(name)
    expect(chatButton.find('.pt-fab-badge').exists()).toBe(unread > 0)
  })

  it('takes the keyboard back once the new movie night window closes', async () => {
    const w = mountFab(undefined, { attachTo: document.body })
    await w.find('.pt-fab-main').trigger('click')
    await w.find('.pt-fab-btn[title="portal.mkEvents.create.title"]').trigger('click')

    await w.findComponent({ name: 'EventCreateModal' }).vm.$emit('close')
    await flushPromises()

    expect(w.findComponent({ name: 'EventCreateModal' }).exists()).toBe(false)
    expect(document.activeElement).toBe(w.find('.pt-fab-main').element)
    w.unmount()
  })

  it('puts the sub-buttons after the toggle, nearest first, so Tab reaches them', async () => {
    const w = mountFab()
    await w.find('.pt-fab-main').trigger('click')

    const order = w.findAll('button').map(b => b.attributes('title') || b.classes()[0])
    expect(order).toEqual([
      'pt-fab-main',
      'portal.chat',
      'portal.surprise.title',
      'portal.mkEvents.create.title',
    ])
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
})
