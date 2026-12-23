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
const account = (name, over = {}) => ({
  emby_user_id: `emby-${name}`,
  username: name,
  is_disabled: false,
  current: false,
  holders: [],
  releases: [],
  ...over,
})
const other = (id, name, state = 'active') => ({
  profile_id: id,
  username: name,
  state,
  administrator: false,
  enters_by_link: state === 'active',
})
const ALICE = account('alice')
const BOB = account('bob', { holders: [other(7, 'bob')] })
const CAROL = account('carol', {
  is_disabled: true,
  releases: [other(8, 'old-carol', 'never_activated')],
})

let wrapper

async function openFor(user = {}) {
  wrapper = mount(RuEmbyLinkModal, {
    props: {
      open: false,
      user: { id: 42, display_name: 'Jane', emby_user_id: null, account_active: true, ...user },
    },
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
  it('offers the free accounts, and those left on an account nobody can enter', async () => {
    await openFor()

    expect(fetchEmbyAccounts).toHaveBeenCalledExactlyOnceWith(42)
    expect(radio(ALICE).element.disabled).toBe(false)
    expect(radio(CAROL).element.disabled).toBe(false)
    expect(wrapper.text()).toContain(`${TEXTS}.linkedTo:{"name":"old-carol"}`)
    expect(wrapper.text()).toContain('requestsAdmin.users.labels.neverActivated')
    expect(submitButton().element.disabled).toBe(true)
  })

  it("shows whose it is, and an administrator's as one", async () => {
    const erin = { ...other(9, 'erin'), administrator: true }
    fetchEmbyAccounts.mockResolvedValue({ items: [BOB, account('erin', { holders: [erin] })] })
    await openFor()

    const said = wrapper.findAll('.ru-import-row').map(row => row.text())
    expect(said[0]).toContain(`${TEXTS}.heldBy:{"name":"bob"}`)
    expect(said[0]).not.toContain('role.admin')
    expect(said[1]).toContain(`${TEXTS}.heldBy:{"name":"erin"}`)
    expect(said[1]).toContain('requestsAdmin.users.filters.role.admin')
  })

  it('marks the current link, with nothing to change there', async () => {
    const mine = account('jane', { current: true })
    fetchEmbyAccounts.mockResolvedValue({ items: [mine] })
    await openFor({ emby_user_id: 'emby-jane' })

    expect(radio(mine).element.disabled).toBe(true)
    expect(wrapper.text()).toContain(`${TEXTS}.current`)
  })

  it('offers the current link again when another account shares it', async () => {
    const shared = account('jane', { current: true, releases: [other(7, 'bob')] })
    fetchEmbyAccounts.mockResolvedValue({ items: [shared] })
    await openFor({ emby_user_id: 'emby-jane' })
    expect(wrapper.text()).toContain(`${TEXTS}.sharedWith:{"name":"bob"}`)

    await pick(shared)

    expect(confirm.mock.calls[0][0].items).toEqual([
      `${TEXTS}.opens`,
      `${TEXTS}.releasesActive:{"name":"bob"}`,
    ])
    expect(linkEmbyAccounts).toHaveBeenCalledOnce()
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

  describe('is what was asked last, for the member shown', () => {
    const MINE = account('jane', { current: true })
    const waiting = () => {
      let answer
      const promise = new Promise(resolve => (answer = resolve))
      return { promise, answer: items => answer({ items }) }
    }
    const shown = () => wrapper.findAll('.ru-import-name').map(name => name.text())

    const next = { id: 43, display_name: 'Bob' }
    const reopened = async () => {
      await wrapper.setProps({ open: false })
      await wrapper.setProps({ open: true, user: next })
    }
    const switched = () => wrapper.setProps({ user: next })

    it.each([
      ['reopened for somebody else', reopened],
      ['open while the member changes', switched],
    ])('when it is %s', async (_case, moveOn) => {
      for (const lateFirst of [true, false]) {
        const [first, second] = [waiting(), waiting()]
        fetchEmbyAccounts.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
        await openFor()
        await moveOn()
        if (lateFirst) {
          first.answer([MINE])
          await flushPromises()
          expect(shown()).toEqual([])
          expect(wrapper.text()).toContain('common.loading')
        }
        second.answer([BOB])
        await flushPromises()
        first.answer([MINE])
        await flushPromises()

        expect(shown()).toEqual(['bob'])
        expect(fetchEmbyAccounts.mock.calls.splice(0)).toEqual([[42], [43]])
        wrapper.unmount()
      }
    })

    it('even if the first call failed since', async () => {
      vi.spyOn(console, 'error').mockImplementation(() => {})
      let fail
      fetchEmbyAccounts.mockReturnValueOnce(new Promise((_, reject) => (fail = reject)))
      await openFor()
      fetchEmbyAccounts.mockResolvedValue({ items: [BOB] })
      await switched()
      fail(new Error('http_502'))
      await flushPromises()

      expect(shown()).toEqual(['bob'])
      console.error.mockRestore()
    })

    it('and stays when the same member is only read again', async () => {
      await openFor()
      await radio(ALICE).setValue()
      await wrapper.setProps({ user: { id: 42, display_name: 'Janet' } })

      expect(fetchEmbyAccounts).toHaveBeenCalledOnce()
      expect(radio(ALICE).element.checked).toBe(true)
    })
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

  it.each([
    ['nobody can be signed in', { emby_user_id: 'emby-gone', account_active: false }],
    ['the link stays the same', { emby_user_id: 'emby-alice' }],
  ])('nothing of devices when %s', async (_case, user) => {
    await openFor(user)
    await pick(ALICE)

    expect(consequences()).toEqual([`${TEXTS}.opens`])
  })

  it('the rights that come with an administrator', async () => {
    await openFor({ administrator: true })
    await pick(ALICE)

    expect(consequences()).toEqual([`${TEXTS}.opens`, `${TEXTS}.administrator:{"name":"Jane"}`])
    expect(confirm.mock.calls[0][0].variant).toBe('danger')
  })

  it('who will lose the account picked', async () => {
    await openFor()
    await pick(CAROL)

    expect(consequences()).toEqual([`${TEXTS}.opens`, `${TEXTS}.releases:{"name":"old-carol"}`])
  })

  it('everyone it is taken from, by name, and who of them is signed out', async () => {
    const shared = account('bob', {
      holders: [other(7, 'bob'), { ...other(9, 'robert', 'expired'), enters_by_link: true }],
      releases: [
        other(8, 'old-bob', 'deactivated'),
        // An administrator comes in with their own password.
        { ...other(10, 'boss'), enters_by_link: false },
      ],
    })
    fetchEmbyAccounts.mockResolvedValue({ items: [shared] })
    await openFor()
    await pick(shared)

    expect(consequences()).toEqual([
      `${TEXTS}.opens`,
      `${TEXTS}.releasesActive:{"name":"bob"}`,
      `${TEXTS}.releasesActive:{"name":"robert"}`,
      `${TEXTS}.releases:{"name":"old-bob"}`,
      `${TEXTS}.releases:{"name":"boss"}`,
    ])
    expect(confirm.mock.calls[0][0].variant).toBe('warn')
  })

  it.each(['holders', 'releases'])('that it is taken from an administrator (%s)', async place => {
    const theirs = account('erin', { [place]: [{ ...other(9, 'erin'), administrator: true }] })
    fetchEmbyAccounts.mockResolvedValue({ items: [theirs] })
    await openFor()
    await pick(theirs)

    expect(confirm.mock.calls[0][0].variant).toBe('danger')
  })
})

describe('linking', () => {
  it('sends the account picked, then says so', async () => {
    await openFor()
    await pick(ALICE)

    expect(linkEmbyAccounts).toHaveBeenCalledExactlyOnceWith(
      [{ profile_id: 42, emby_user_id: 'emby-alice' }],
      [],
    )
    expect(showToast).toHaveBeenCalledWith('requestsAdmin.users.toasts.embyLinked', 'ok')
    expect(wrapper.emitted('linked')).toHaveLength(1)
  })

  it.each([
    ['a free one', ALICE],
    ["another member's", BOB],
  ])('does nothing when the administrator says no to %s', async (_case, account) => {
    confirm.mockResolvedValue(false)
    await openFor()
    await pick(account)

    expect(linkEmbyAccounts).not.toHaveBeenCalled()
    expect(wrapper.emitted('linked')).toBeUndefined()
  })

  it('is for the member named in the question, whoever is shown since', async () => {
    let agree
    confirm.mockReturnValue(new Promise(resolve => (agree = resolve)))
    await openFor()
    await pick(ALICE)
    await wrapper.setProps({ user: { id: 43, display_name: 'Bob' } })
    agree(true)
    await flushPromises()

    expect(linkEmbyAccounts.mock.calls[0][0]).toEqual([
      { profile_id: 42, emby_user_id: 'emby-alice' },
    ])
  })

  it('takes it from the members named, and from nobody else', async () => {
    await openFor()
    await pick(BOB)

    expect(linkEmbyAccounts).toHaveBeenCalledExactlyOnceWith(
      [{ profile_id: 42, emby_user_id: 'emby-bob' }],
      [7],
    )
  })

  it('shows who holds it now when it changed hands meanwhile', async () => {
    linkEmbyAccounts.mockResolvedValue({ refused: [{ profile_id: 42, error: 'link_held' }] })
    await openFor()
    fetchEmbyAccounts.mockResolvedValue({ items: [{ ...ALICE, holders: [other(9, 'robert')] }] })
    await pick(ALICE)

    expect(wrapper.text()).toContain(`${TEXTS}.heldBy:{"name":"robert"}`)
    expect(radio(ALICE).element.checked).toBe(true)
    await submitButton().trigger('click')
    await flushPromises()
    expect(linkEmbyAccounts.mock.calls[1][1]).toEqual([9])
  })

  it('has nothing left to link when the account picked is gone meanwhile', async () => {
    linkEmbyAccounts.mockResolvedValue({ refused: [{ profile_id: 42, error: 'user_not_found' }] })
    await openFor()
    fetchEmbyAccounts.mockResolvedValue({ items: [BOB] })
    await pick(ALICE)

    expect(submitButton().element.disabled).toBe(true)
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

  it('neither closes nor sends again while the link is being made', async () => {
    let answer
    linkEmbyAccounts.mockReturnValue(new Promise(resolve => (answer = resolve)))
    await openFor()
    await pick(ALICE)

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect(wrapper.emitted('close')).toBeUndefined()
    expect(submitButton().element.disabled).toBe(true)

    answer({ ok: true, linked: 1, refused: [] })
    await flushPromises()
    expect(submitButton().element.disabled).toBe(false)
  })
})
