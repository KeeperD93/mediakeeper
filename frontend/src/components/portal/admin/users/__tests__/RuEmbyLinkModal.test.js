/**
 * The window where an administrator picks the Emby account that opens a member's:
 * what can be picked, what is said before it is done, and what is sent.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const { fetchEmbyAccounts, linkEmbyAccounts, confirm, showToast } = vi.hoisted(() => ({
  fetchEmbyAccounts: vi.fn(),
  linkEmbyAccounts: vi.fn(),
  confirm: vi.fn(),
  showToast: vi.fn(),
}))

vi.mock('@/i18n', () => ({ default: {}, getLocale: () => 'fr' }))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key, params) => (params ? `${key}:${JSON.stringify(params)}` : key) }),
}))
vi.mock('@/composables/portal/usePortalAdminUsers', () => ({
  usePortalAdminUsers: () => ({ fetchEmbyAccounts, linkEmbyAccounts }),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => confirm }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/useApi', () => ({
  resolveScopedError: (scope, code) => `${scope}.${code}`,
}))

import RuEmbyLinkModal from '@/components/portal/admin/users/RuEmbyLinkModal.vue'

const TEXTS = 'requestsAdmin.users.embyLink'
const ERRORS = 'requestsAdmin.users.errors'
const ALICE = { emby_user_id: 'emby-a', username: 'alice', is_disabled: false, holder: null }
const BOB = {
  emby_user_id: 'emby-b',
  username: 'bob',
  is_disabled: false,
  holder: { profile_id: 7, username: 'bob', live: true },
}
const CAROL = {
  emby_user_id: 'emby-c',
  username: 'carol',
  is_disabled: true,
  holder: { profile_id: 8, username: 'old-carol', live: false },
}

let wrapper

async function openFor(user = {}) {
  wrapper = mount(RuEmbyLinkModal, {
    props: { open: false, user: { id: 42, display_name: 'Jane', emby_user_id: null, ...user } },
    attachTo: document.body,
  })
  await wrapper.setProps({ open: true })
  await flushPromises()
}

const radio = account => wrapper.get(`input[value="${account.emby_user_id}"]`)
const submitButton = () => wrapper.get('.ru-btn--primary')

async function pick(account) {
  await radio(account).setValue()
  await submitButton().trigger('click')
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  fetchEmbyAccounts.mockResolvedValue({ items: [ALICE, BOB, CAROL] })
  linkEmbyAccounts.mockResolvedValue({ ok: true, linked: 1, refused: [] })
  confirm.mockResolvedValue(true)
})

afterEach(() => wrapper.unmount())

describe('what can be picked', () => {
  it('offers the free accounts, and those their former owner no longer uses', async () => {
    await openFor()

    expect(radio(ALICE).element.disabled).toBe(false)
    expect(radio(CAROL).element.disabled).toBe(false)
    expect(wrapper.text()).toContain(`${TEXTS}.leftOn:{"name":"old-carol"}`)
    expect(submitButton().element.disabled).toBe(true)
  })

  it("shows whose it is, and does not offer another member's", async () => {
    await openFor()

    expect(radio(BOB).element.disabled).toBe(true)
    expect(wrapper.text()).toContain(`${TEXTS}.heldBy:{"name":"bob"}`)
  })

  it('marks the current link, with nothing to change there', async () => {
    await openFor({ id: 7, emby_user_id: 'emby-b' })

    expect(radio(BOB).element.disabled).toBe(true)
    expect(wrapper.text()).toContain(`${TEXTS}.current`)
    expect(wrapper.text()).not.toContain(`${TEXTS}.heldBy`)
  })

  it('says why the list is empty', async () => {
    fetchEmbyAccounts.mockResolvedValue({ error: 'no_source' })
    await openFor()

    expect(wrapper.get('[role="alert"]').text()).toBe(`${ERRORS}.no_source`)
  })

  it('says that loading failed', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    fetchEmbyAccounts.mockRejectedValue(new Error('http_502'))
    await openFor()

    expect(wrapper.get('[role="alert"]').text()).toBe(`${ERRORS}.http_502`)
    console.error.mockRestore()
  })

  it('forgets what was picked when it opens again', async () => {
    await openFor()
    await radio(ALICE).setValue()
    await wrapper.setProps({ open: false })
    await wrapper.setProps({ open: true })
    await flushPromises()

    expect(radio(ALICE).element.checked).toBe(false)
    expect(submitButton().element.disabled).toBe(true)
  })
})

describe('what is said before linking', () => {
  const consequences = () => confirm.mock.calls[0][0].items

  it('who will enter, for a member linked to nobody', async () => {
    await openFor()
    await pick(ALICE)

    expect(confirm.mock.calls[0][0].message).toBe(`${TEXTS}.confirm:{"name":"Jane","emby":"alice"}`)
    expect(consequences()).toEqual([`${TEXTS}.opens`])
  })

  it('that the devices will be signed out, when a link is replaced', async () => {
    await openFor({ emby_user_id: 'emby-gone' })
    await pick(ALICE)

    expect(consequences()).toEqual([`${TEXTS}.opens`, `${TEXTS}.signsOut`])
  })

  it('who will lose the account picked', async () => {
    await openFor()
    await pick(CAROL)

    expect(consequences()).toEqual([`${TEXTS}.opens`, `${TEXTS}.releases:{"name":"old-carol"}`])
  })
})

describe('linking', () => {
  it('sends the account picked, then says so', async () => {
    await openFor()
    await pick(ALICE)

    expect(linkEmbyAccounts).toHaveBeenCalledExactlyOnceWith([
      { profile_id: 42, emby_user_id: 'emby-a' },
    ])
    expect(showToast).toHaveBeenCalledWith('requestsAdmin.users.toasts.embyLinked', 'ok')
    expect(wrapper.emitted('linked')).toHaveLength(1)
  })

  it('does nothing when the administrator says no', async () => {
    confirm.mockResolvedValue(false)
    await openFor()
    await pick(ALICE)

    expect(linkEmbyAccounts).not.toHaveBeenCalled()
    expect(wrapper.emitted('linked')).toBeUndefined()
  })

  it.each([
    ['a refusal', { ok: true, linked: 0, refused: [{ profile_id: 42, error: 'link_held' }] }],
    ['a media server that no longer answers', { error: 'link_held' }],
  ])('gives the reason of %s and stays open', async (_case, answer) => {
    linkEmbyAccounts.mockResolvedValue(answer)
    await openFor()
    await pick(ALICE)

    expect(showToast).toHaveBeenCalledExactlyOnceWith(`${ERRORS}.link_held`, 'err')
    expect(wrapper.emitted('linked')).toBeUndefined()
    expect(submitButton().element.disabled).toBe(false)
  })

  it('says a failed call failed', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    linkEmbyAccounts.mockRejectedValue(new Error('http_500'))
    await openFor()
    await pick(ALICE)

    expect(showToast).toHaveBeenCalledExactlyOnceWith(`${ERRORS}.http_500`, 'err')
    console.error.mockRestore()
  })
})

describe('keyboard', () => {
  it('starts on the close button, and Escape closes', async () => {
    await openFor()
    expect(document.activeElement).toBe(wrapper.get('.atl-close').element)

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('does not close while the link is being made', async () => {
    let answer
    linkEmbyAccounts.mockReturnValue(new Promise(resolve => (answer = resolve)))
    await openFor()
    await pick(ALICE)

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect(wrapper.emitted('close')).toBeUndefined()

    answer({ ok: true, linked: 1, refused: [] })
    await flushPromises()
  })
})
