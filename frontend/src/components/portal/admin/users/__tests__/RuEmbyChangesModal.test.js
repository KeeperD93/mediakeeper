/**
 * The window that lists the Emby links the sync left alone: what is ticked from the start,
 * what is said of each, and what is sent.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'

const { confirm } = vi.hoisted(() => ({ confirm: vi.fn() }))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key, params) => (params ? `${key}:${JSON.stringify(params)}` : key) }),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => confirm }))

import RuEmbyChangesModal from '@/components/portal/admin/users/RuEmbyChangesModal.vue'

const TEXTS = 'requestsAdmin.users.embyChanges'
const LINK = 'requestsAdmin.users.embyLink'
const LABELS = 'requestsAdmin.users.labels'
const other = (id, name, state = 'active') => ({
  profile_id: id,
  username: name,
  state,
  administrator: false,
  enters_by_link: state === 'active',
})
const change = (id, name, over = {}) => ({
  ...other(id, name),
  emby_user_id: `emby-${name}`,
  emby_username: name,
  gone: false,
  linked_to: null,
  shared: false,
  holders: [],
  releases: [],
  preselected: false,
  ...over,
})
const GONE = change(1, 'alice', { gone: true })
const RENAMED = change(2, 'bob', { linked_to: 'robert', state: 'expired' })
const LEFT_ON = change(3, 'carol', {
  // The second comes in with a password of their own.
  releases: [
    other(9, 'carol.m', 'never_activated'),
    { ...other(10, 'boss'), enters_by_link: false },
  ],
})
const HELD = change(4, 'dave', { holders: [other(8, 'david')] })
const sharedBy = (id, name, with_) =>
  change(id, name, {
    emby_user_id: 'emby-x',
    emby_username: 'erin',
    linked_to: 'erin',
    shared: true,
    releases: [with_],
  })
const ERIN = sharedBy(5, 'erin', other(6, 'frank'))
const FRANK = sharedBy(6, 'frank', other(5, 'erin'))

const open = (changes = [GONE, RENAMED, LEFT_ON, HELD]) =>
  mount(RuEmbyChangesModal, { props: { changes } })
const boxes = w => w.findAll('input[type="checkbox"]')
const ticked = w => boxes(w).map(box => box.element.checked)
const button = (w, kind) => w.get(`.ru-btn--${kind}`)

async function send(w) {
  await button(w, 'primary').trigger('click')
  await flushPromises()
}

beforeEach(() => {
  confirm.mockReset().mockResolvedValue(true)
})

describe('what is ticked', () => {
  it('stays closed when nothing waits', () => {
    expect(open([]).find('[role="dialog"]').exists()).toBe(false)
  })

  it('is nothing from the start: a link that died alone may hide a namesake', () => {
    const w = open()

    expect(ticked(w)).toEqual([false, false, false, false])
    expect(w.text()).toContain(`${TEXTS}.intro`)
  })

  it('is what a reinstall of Emby alone explains, and the window says so', () => {
    const w = open([{ ...GONE, preselected: true }, RENAMED])

    expect(ticked(w)).toEqual([true, false])
    expect(w.text()).toContain(`${TEXTS}.reinstalled`)
    expect(w.text()).not.toContain(`${TEXTS}.intro`)
  })

  it('is never an Emby account another member keeps', () => {
    expect(boxes(open()).map(box => box.element.disabled)).toEqual([false, false, false, true])
  })

  it('is one member at most for the same Emby account', async () => {
    const w = open([ERIN, FRANK])
    await boxes(w)[0].setValue(true)
    await boxes(w)[1].setValue(true)
    expect(ticked(w)).toEqual([false, true])

    await boxes(w)[1].setValue(false)
    expect(ticked(w)).toEqual([false, false])
  })
})

it('says of each its link today, the one it would get, and who would lose it', () => {
  const lines = open([GONE, RENAMED, LEFT_ON, HELD, ERIN])
    .findAll('.ru-import-row')
    .map(row => row.findAll('.ru-import-meta').map(line => line.text()))

  expect(lines).toEqual([
    [`${TEXTS}.gone`, `${TEXTS}.target:{"emby":"alice"}`],
    [`${TEXTS}.linkedTo:{"emby":"robert"}`, `${TEXTS}.target:{"emby":"bob"}`],
    [
      `${TEXTS}.none`,
      `${TEXTS}.target:{"emby":"carol"}`,
      `${LINK}.releases:{"name":"carol.m"} ${LABELS}.neverActivated`,
      `${LINK}.releases:{"name":"boss"}`,
    ],
    [`${TEXTS}.none`, `${TEXTS}.held:{"emby":"dave","name":"david"}`],
    [`${TEXTS}.shared:{"emby":"erin","name":"frank"}`, `${LINK}.releasesActive:{"name":"frank"}`],
  ])
})

it('shows who administers, and whose access has ended', () => {
  const w = open([{ ...GONE, administrator: true }, RENAMED])
  const names = w.findAll('.ru-import-name').map(name => name.text())

  // In the accent colour, like the role in the list, it could not be read here.
  expect(w.get('.ru-badge').classes()).toContain('ru-badge--danger')
  expect(names).toEqual(['alice requestsAdmin.users.filters.role.admin', `bob ${LABELS}.expired`])
})

describe('what is sent', () => {
  it('is the ticked ones, and them alone', async () => {
    const w = open()
    await boxes(w)[1].setValue(true)
    await boxes(w)[2].setValue(true)
    await send(w)

    expect(confirm).not.toHaveBeenCalled()
    expect(w.emitted('apply')).toEqual([
      [
        [
          { profile_id: 2, emby_user_id: 'emby-bob' },
          { profile_id: 3, emby_user_id: 'emby-carol' },
        ],
      ],
    ])
  })

  it.each([
    [true, 1],
    [false, 0],
  ])('asks again before an administrator is linked (%s)', async (agreed, sent) => {
    confirm.mockResolvedValue(agreed)
    const w = open([{ ...GONE, administrator: true }, RENAMED])
    await boxes(w)[0].setValue(true)
    await boxes(w)[1].setValue(true)
    await send(w)

    expect(confirm.mock.calls[0][0]).toMatchObject({ items: ['alice'], variant: 'danger' })
    expect(w.emitted('apply') ?? []).toHaveLength(sent)
  })

  it('is nothing while nothing is ticked', () => {
    expect(button(open(), 'primary').element.disabled).toBe(true)
  })

  it('is sent once: the window waits for the answer', async () => {
    const w = open([{ ...GONE, preselected: true }])
    await w.setProps({ busy: true })
    await button(w, 'ghost').trigger('click')

    expect(w.emitted('close')).toBeUndefined()
    expect(button(w, 'primary').element.disabled).toBe(true)

    await w.setProps({ busy: false })
    await button(w, 'ghost').trigger('click')
    expect(w.emitted('close')).toHaveLength(1)
  })
})

it('takes the keyboard when it opens, and Escape closes it', async () => {
  const w = mount(RuEmbyChangesModal, { props: { changes: [] }, attachTo: document.body })
  await w.setProps({ changes: [GONE] })
  await nextTick()
  expect(document.activeElement).toBe(w.get('.atl-close').element)

  document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
  expect(w.emitted('close')).toHaveLength(1)
  w.unmount()
})
