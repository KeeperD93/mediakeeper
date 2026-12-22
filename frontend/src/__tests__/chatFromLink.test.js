/**
 * The chat opened by an address (`?open=chat`), as a pushed message does: the page
 * starts cold and the panel is there before the rooms are. Real FAB, panel and chat
 * store, in the order of the layout; only the HTTP, the socket and the router are
 * faked. No Teleport stub: it remounts the panel at each render and hides the defect.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, reactive, ref, watch } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import i18n from '@/i18n'

const fakes = vi.hoisted(() => ({ get: null, post: null, route: null }))
vi.mock('vue-router', () => ({
  useRoute: () => fakes.route,
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}))
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet: url => fakes.get(url), apiPost: url => fakes.post(url) }),
}))
const profile = ref({ user_id: 7, chat_enabled: true })
vi.mock('@/composables/portal/usePortalAuth', () => ({ usePortalAuth: () => ({ profile }) }))

import HomeFab from '@/components/portal/HomeFab.vue'
import { usePortalChat } from '@/composables/portal/usePortalChat'

class FakeSocket {
  static OPEN = 1
  static CLOSED = 3
  readyState = 1
  close() {}
  send() {}
}

const Layout = defineComponent({
  setup() {
    const { initGlobalChat } = usePortalChat()
    watch(profile, value => initGlobalChat(value), { immediate: true })
    return () => h(HomeFab)
  },
})

const answers = {
  '/rooms': { items: [{ id: 1, type: 'lounge', name: 'lounge' }] },
  '/unread': { unread: 1 },
  '/messages': {
    items: [{ id: 5, room_id: 1, user_id: 8, user_name: 'Bob', content: 'Alice, tu viens ?' }],
    has_more: false,
  },
}

let wrapper
let roomsArrive

describe('the chat opened by an address', () => {
  beforeEach(() => {
    vi.stubGlobal('WebSocket', FakeSocket)
    fakes.route = reactive({ path: '/portal', query: { open: 'chat' }, hash: '' })
    fakes.post = vi.fn(async () => ({ message: null }))
    const held = new Promise(resolve => {
      roomsArrive = resolve
    })
    fakes.get = vi.fn(async url => {
      await held
      const path = url.split('?')[0]
      return answers[Object.keys(answers).find(end => path.endsWith(end))]
    })
    wrapper = mount(Layout, { global: { plugins: [i18n] }, attachTo: document.body })
  })

  afterEach(() => {
    wrapper.unmount()
    usePortalChat().shutdownGlobalChat()
    usePortalChat().rooms.value = []
    vi.unstubAllGlobals()
  })

  it('shows the messages and takes an answer once the rooms arrive', async () => {
    await flushPromises()
    const panel = document.querySelector('.pt-chat')
    expect(panel).not.toBeNull()
    expect(panel.textContent).not.toContain('Alice, tu viens ?')

    roomsArrive()
    await flushPromises()

    expect(panel.textContent).toContain('Alice, tu viens ?')
    // Entered once, however many of the panel's sources spoke up.
    expect(fakes.get.mock.calls.filter(([url]) => url.includes('/messages'))).toHaveLength(1)

    const field = document.querySelector('.pt-chat-field')
    field.value = 'oui !'
    field.dispatchEvent(new Event('input'))
    await flushPromises()
    document.querySelector('.pt-chat-send').click()
    await flushPromises()
    expect(fakes.post).toHaveBeenCalledWith('/api/portal/chat/rooms/1/messages')
  })
})
