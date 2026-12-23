import { describe, it, expect, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { nextTick } from 'vue'

const patchIdentity = vi.fn()
const resetDisplayName = vi.fn()
const confirmMock = vi.fn()
const showToast = vi.fn()

vi.mock('@/i18n', () => ({ getLocale: () => 'fr' }))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (k, p) => (p ? `${k}:${JSON.stringify(p)}` : k) }),
}))

vi.mock('@/composables/portal/usePortalAdminUsers', () => ({
  usePortalAdminUsers: () => ({
    patchIdentity,
    resetDisplayName,
    fetchEmbyAccounts: async () => ({ items: [] }),
  }),
}))

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ showToast }),
}))

// The screen's own reason when its scope words it, nothing over a rate limit
// (its toast says it), else the given fallback.
vi.mock('@/composables/useApi', () => ({
  resolveScopedError: (scope, code, fallbackKey) => {
    if (code === 'display_name_empty') return `${scope}.${code}`
    return code === 'rate_limited_notified' ? '' : fallbackKey
  },
}))

vi.mock('@/composables/useConfirm', () => ({
  useConfirm: () => confirmMock,
}))

import RuTabIdentity from '@/components/portal/admin/users/tabs/RuTabIdentity.vue'
import RuEmbyLinkModal from '@/components/portal/admin/users/RuEmbyLinkModal.vue'

function mkUser(over = {}) {
  return {
    id: 42,
    username: 'jdoe',
    display_name: 'Jane',
    first_name: 'Jane',
    last_name: 'Doe',
    email: 'jane@example.com',
    source: 'local',
    ...over,
  }
}

describe('RuTabIdentity', () => {
  function inputByMaxlength(w, max) {
    return w.findAll('input').find(i => i.attributes('maxlength') === String(max))
  }

  it('rehydrates the form when the user prop changes after emit("changed")', async () => {
    const w = mount(RuTabIdentity, { props: { user: mkUser() } })

    const displayInput = inputByMaxlength(w, 50)
    const firstNameInput = w.findAll('input[maxlength="100"]')[0]
    expect(displayInput.element.value).toBe('Jane')
    expect(firstNameInput.element.value).toBe('Jane')

    await displayInput.setValue('Janet')
    expect(displayInput.element.value).toBe('Janet')

    await w.setProps({ user: mkUser({ display_name: 'Janet', first_name: 'JanetUpdated' }) })
    await nextTick()
    expect(displayInput.element.value).toBe('Janet')
    expect(firstNameInput.element.value).toBe('JanetUpdated')
  })

  it('keeps what is being typed when the same member is read again', async () => {
    const w = mount(RuTabIdentity, { props: { user: mkUser() } })
    const [firstName, lastName] = w.findAll('input[maxlength="100"]')
    const email = inputByMaxlength(w, 255)
    await firstName.setValue('Janet')
    await lastName.setValue('')

    // Linked meanwhile: the email comes from the Emby account.
    await w.setProps({ user: mkUser({ email: 'jane@emby.test' }) })
    await w.setProps({ user: mkUser({ email: 'jane@emby.test' }) })

    expect([firstName, lastName, email].map(input => input.element.value)).toEqual([
      'Janet',
      '',
      'jane@emby.test',
    ])
  })

  it('never carries what was typed over to another member', async () => {
    const w = mount(RuTabIdentity, { props: { user: mkUser() } })
    await inputByMaxlength(w, 255).setValue('janet@example.com')

    await w.setProps({ user: mkUser({ id: 43, email: '' }) })

    expect(inputByMaxlength(w, 255).element.value).toBe('')
  })

  it('hydrates the form from the PATCH response so the displayed value is the persisted one', async () => {
    patchIdentity.mockResolvedValue({
      ok: true,
      changed: { display_name: 'Janet' },
      user: mkUser({ display_name: 'Janet' }),
    })
    const w = mount(RuTabIdentity, { props: { user: mkUser() } })

    const displayInput = inputByMaxlength(w, 50)
    await displayInput.setValue('  Janet  ')

    await w.find('form').trigger('submit.prevent')
    await flushPromises()

    expect(patchIdentity).toHaveBeenCalledWith(
      42,
      expect.objectContaining({ display_name: 'Janet' }),
    )
    expect(displayInput.element.value).toBe('Janet')
    expect(w.emitted('changed')).toBeTruthy()
  })

  it('leaves the form of the next member alone when a slow save answers', async () => {
    let answer
    patchIdentity.mockReturnValueOnce(new Promise(resolve => (answer = resolve)))
    const w = mount(RuTabIdentity, { props: { user: mkUser() } })
    await w.find('form').trigger('submit.prevent')
    await w.setProps({ user: mkUser({ id: 43, email: 'bob@example.com' }) })
    answer({ ok: true, changed: {}, user: mkUser() })
    await flushPromises()

    expect(inputByMaxlength(w, 255).element.value).toBe('bob@example.com')
  })

  it('arms the display-name reset and emits changed when the admin confirms', async () => {
    confirmMock.mockResolvedValueOnce(true)
    resetDisplayName.mockResolvedValueOnce({ ok: true })
    const w = mount(RuTabIdentity, { props: { user: mkUser() } })

    const resetBtn = w
      .findAll('button[type="button"]')
      .find(b => b.text().includes('displayNameResetAction'))
    expect(resetBtn?.exists()).toBe(true)
    await resetBtn.trigger('click')
    await flushPromises()

    expect(confirmMock).toHaveBeenCalled()
    expect(resetDisplayName).toHaveBeenCalledWith(42)
    expect(w.emitted('changed')).toBeTruthy()
  })

  it('does not call the API when the admin cancels the confirm dialog', async () => {
    confirmMock.mockResolvedValueOnce(false)
    resetDisplayName.mockClear()
    const w = mount(RuTabIdentity, { props: { user: mkUser() } })

    const resetBtn = w
      .findAll('button[type="button"]')
      .find(b => b.text().includes('displayNameResetAction'))
    await resetBtn.trigger('click')
    await flushPromises()

    expect(confirmMock).toHaveBeenCalled()
    expect(resetDisplayName).not.toHaveBeenCalled()
  })

  it('disables the reset button when the flag is already set', () => {
    const w = mount(RuTabIdentity, {
      props: { user: mkUser({ display_name_must_set: true }) },
    })
    const resetBtn = w
      .findAll('button[type="button"]')
      .find(b => b.text().includes('displayNameResetAction'))
    expect(resetBtn.attributes('disabled')).toBeDefined()
  })

  describe('the Emby link', () => {
    const linkButton = w =>
      w.findAll('button').find(b => b.text() === 'requestsAdmin.users.embyLink.title')

    it('is offered on a local account too, unless its own password opens it', () => {
      const offered = over =>
        linkButton(mount(RuTabIdentity, { props: { user: mkUser(over) } })) !== undefined

      expect(offered({ emby_linkable: true })).toBe(true)
      expect(offered({ emby_linkable: false })).toBe(false)
    })

    it('opens the choice of a member, then has the drawer read them again', async () => {
      const w = mount(RuTabIdentity, { props: { user: mkUser({ emby_linkable: true }) } })
      await linkButton(w).trigger('click')
      const choice = w.getComponent(RuEmbyLinkModal)
      expect(choice.props('open')).toBe(true)

      choice.vm.$emit('linked')
      await nextTick()

      expect(choice.props('open')).toBe(false)
      expect(w.emitted('changed')).toHaveLength(1)
    })

    it('says when there is none', async () => {
      const w = mount(RuTabIdentity, { props: { user: mkUser({ emby_linkable: true }) } })
      expect(w.text()).toContain('requestsAdmin.users.embyLink.none')

      await w.setProps({ user: mkUser({ emby_linkable: true, emby_user_id: 'emby-a' }) })
      expect(w.text()).not.toContain('requestsAdmin.users.embyLink.none')
    })
  })

  describe('a failed save', () => {
    async function saveFails(code) {
      showToast.mockClear()
      patchIdentity.mockRejectedValueOnce(new Error(code))
      const w = mount(RuTabIdentity, { props: { user: mkUser() } })
      await w.find('form').trigger('submit.prevent')
      await flushPromises()
      return showToast.mock.calls.map(([message]) => message)
    }

    it('shows the identity error the server gave', async () => {
      expect(await saveFails('display_name_empty')).toEqual([
        'requestsAdmin.users.errors.display_name_empty',
      ])
    })

    it('falls back to the generic error otherwise', async () => {
      expect(await saveFails('http_500')).toEqual(['common.error'])
    })

    it('adds nothing to the rate-limit toast', async () => {
      expect(await saveFails('rate_limited_notified')).toEqual([])
    })
  })

  describe('a failed display-name reset', () => {
    async function resetFails(code) {
      showToast.mockClear()
      confirmMock.mockResolvedValueOnce(true)
      resetDisplayName.mockRejectedValueOnce(new Error(code))
      const w = mount(RuTabIdentity, { props: { user: mkUser() } })
      const resetBtn = w
        .findAll('button[type="button"]')
        .find(b => b.text().includes('displayNameResetAction'))
      await resetBtn.trigger('click')
      await flushPromises()
      return showToast.mock.calls.map(([message]) => message)
    }

    it('says it failed instead of staying silent', async () => {
      expect(await resetFails('http_500')).toEqual(['common.error'])
    })

    it('adds nothing to the rate-limit toast', async () => {
      expect(await resetFails('rate_limited_notified')).toEqual([])
    })
  })
})
