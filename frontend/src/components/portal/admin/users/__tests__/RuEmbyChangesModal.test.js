/**
 * The window that lists the Emby links the sync left alone: what is ticked from the start,
 * what is said of each, and what is sent.
 */
import { describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key, params) => (params ? `${key}:${JSON.stringify(params)}` : key) }),
}))

import RuEmbyChangesModal from '@/components/portal/admin/users/RuEmbyChangesModal.vue'

const TEXTS = 'requestsAdmin.users.embyChanges'
const change = (id, name, over = {}) => ({
  profile_id: id,
  username: name,
  emby_user_id: `emby-${name}`,
  emby_username: name,
  gone: false,
  linked_to: null,
  holder: null,
  ...over,
})
const GONE = change(1, 'alice', { gone: true })
const RENAMED = change(2, 'bob', { linked_to: 'robert' })
const LEFT_ON = change(3, 'carol', {
  gone: true,
  holder: { profile_id: 9, username: 'old-carol', live: false },
})
const HELD = change(4, 'dave', { holder: { profile_id: 8, username: 'david', live: true } })

const open = (props = {}) =>
  mount(RuEmbyChangesModal, {
    props: { changes: [GONE, RENAMED, LEFT_ON, HELD], ...props },
  })
const boxes = w => w.findAll('input[type="checkbox"]')
const button = (w, kind) => w.get(`.ru-btn--${kind}`)

describe('RuEmbyChangesModal', () => {
  it('stays closed when nothing waits', () => {
    expect(open({ changes: [] }).find('[role="dialog"]').exists()).toBe(false)
  })

  it('ticks from the start only a dead link whose new Emby account is free', () => {
    const w = open()

    expect(boxes(w).map(b => b.element.checked)).toEqual([true, false, false, false])
    expect(boxes(w).map(b => b.element.disabled)).toEqual([false, false, false, true])
  })

  it('says of each what it is linked to today, and who holds the other', () => {
    const lines = open()
      .findAll('.ru-import-row')
      .map(row => row.findAll('.ru-import-meta').map(line => line.text()))

    expect(lines).toEqual([
      [`${TEXTS}.gone`],
      [`${TEXTS}.linkedTo:{"emby":"robert"}`],
      [`${TEXTS}.gone`, `${TEXTS}.releases:{"emby":"carol","name":"old-carol"}`],
      [`${TEXTS}.none`, `${TEXTS}.held:{"emby":"dave","name":"david"}`],
    ])
  })

  it('sends the ticked ones, and them alone', async () => {
    const w = open()
    await boxes(w)[0].setValue(false)
    await boxes(w)[1].setValue(true)
    await boxes(w)[2].setValue(true)
    await button(w, 'primary').trigger('click')

    expect(w.emitted('apply')).toEqual([
      [
        [
          { profile_id: 2, emby_user_id: 'emby-bob' },
          { profile_id: 3, emby_user_id: 'emby-carol' },
        ],
      ],
    ])
  })

  it('has nothing to send while nothing is ticked', async () => {
    const w = open()
    await boxes(w)[0].setValue(false)

    expect(button(w, 'primary').element.disabled).toBe(true)
  })

  it('waits for the answer before it can be closed or sent again', async () => {
    const w = open({ busy: true })
    await button(w, 'ghost').trigger('click')

    expect(w.emitted('close')).toBeUndefined()
    expect(button(w, 'primary').element.disabled).toBe(true)

    await w.setProps({ busy: false })
    await button(w, 'ghost').trigger('click')
    expect(w.emitted('close')).toHaveLength(1)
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
})
