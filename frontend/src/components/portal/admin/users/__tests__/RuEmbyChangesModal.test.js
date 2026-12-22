/**
 * The window that lists the Emby links the sync left alone: what is ticked from the start,
 * what is said of each, and what is sent.
 */
import { describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key, params) => (params ? `${key}:${JSON.stringify(params)}` : key) }),
}))

import RuEmbyChangesModal from '@/components/portal/admin/users/RuEmbyChangesModal.vue'

const TEXTS = 'requestsAdmin.users.embyChanges'
const LINK = 'requestsAdmin.users.embyLink'
const LABELS = 'requestsAdmin.users.labels'
const other = (id, name, state = 'active') => ({
  profile_id: id,
  username: name,
  state,
  administrator: false,
})
const change = (id, name, over = {}) => ({
  ...other(id, name),
  emby_user_id: `emby-${name}`,
  emby_username: name,
  gone: false,
  linked_to: null,
  shared: false,
  holder: null,
  releases: [],
  ...over,
})
const GONE = change(1, 'alice', { gone: true })
const RENAMED = change(2, 'bob', { linked_to: 'robert' })
const LEFT_ON = change(3, 'carol', { releases: [other(9, 'carol.m', 'never_activated')] })
const HELD = change(4, 'dave', { holder: other(8, 'david') })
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

describe('what is ticked', () => {
  it('stays closed when nothing waits', () => {
    expect(open([]).find('[role="dialog"]').exists()).toBe(false)
  })

  it('is from the start only a dead link whose new Emby account is free', () => {
    expect(ticked(open())).toEqual([true, false, false, false])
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
    ],
    [`${TEXTS}.none`, `${TEXTS}.held:{"emby":"dave","name":"david"}`],
    [`${TEXTS}.shared:{"emby":"erin","name":"frank"}`, `${LINK}.releasesActive:{"name":"frank"}`],
  ])
})

describe('what is sent', () => {
  it('is the ticked ones, and them alone', async () => {
    const w = open()
    await boxes(w)[0].setValue(false)
    await boxes(w)[1].setValue(true)
    await boxes(w)[2].setValue(true)
    await send(w)

    expect(w.emitted('apply')).toEqual([
      [
        [
          { profile_id: 2, emby_user_id: 'emby-bob' },
          { profile_id: 3, emby_user_id: 'emby-carol' },
        ],
      ],
    ])
  })

  it('is nothing while nothing is ticked', () => {
    expect(button(open([RENAMED]), 'primary').element.disabled).toBe(true)
  })

  it('is sent once: the window waits for the answer', async () => {
    const w = open([GONE])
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
