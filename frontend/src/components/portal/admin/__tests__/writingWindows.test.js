/**
 * A click beside a window where an administrator writes never closes it: what is typed
 * would be lost. The cross, « Cancel » and Escape do.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { mountInFrench } from '@/__tests__/pollFixtures'

vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => vi.fn() }))
vi.mock('@/composables/portal/usePortalAdminUsers', () => ({ usePortalAdminUsers: () => ({}) }))

import AdminNewsForm from '../AdminNewsForm.vue'
import RejectReasonModal from '../RejectReasonModal.vue'
import XpEventForm from '../AdminXpEvents/XpEventForm.vue'
import PollForm from '../polls/PollForm.vue'
import RuBulkPermsModal from '../users/RuBulkPermsModal.vue'
import RuLocalCreateModal from '../users/RuLocalCreateModal.vue'
import RuNotifyModal from '../users/RuNotifyModal.vue'

const bonus = {
  form: { name: '', description: '', multiplier: 2, starts_at: '', ends_at: '', enabled: true },
  selectedActions: [],
  selectedLibraries: [],
  libraries: [],
  canSave: false,
}
const audiences = { everyone: 1, staff: 1, admins: 1, moderators: 0 }

const WINDOWS = [
  ['a news item', AdminNewsForm, {}, 'close'],
  ['an XP bonus', XpEventForm, bonus, 'close'],
  ['a poll', PollForm, { audiences }, 'close'],
  ['the reason of a refusal', RejectReasonModal, {}, 'cancel'],
  ['a message to a member', RuNotifyModal, {}, 'close'],
  ['a new local account', RuLocalCreateModal, {}, 'close'],
  ['the permissions of several members', RuBulkPermsModal, { count: 2 }, 'close'],
]

describe.each(WINDOWS)('the window of %s', (_, component, props, closing) => {
  let wrapper
  const closings = () => wrapper.emitted(closing) ?? []

  beforeEach(async () => {
    wrapper = mountInFrench(component, { props })
    // Those the parent keeps mounted reset their fields when they open.
    if ('open' in wrapper.props()) await wrapper.setProps({ open: true })
    await flushPromises()
  })
  afterEach(() => wrapper.unmount())

  it('stays open on a click beside it', async () => {
    const overlay = wrapper.get('[class*="overlay"]')
    for (const event of ['mousedown', 'pointerdown', 'click']) await overlay.trigger(event)
    await flushPromises()
    expect(closings()).toHaveLength(0)
  })

  it('closes from its cross, from « Annuler » and from Escape', async () => {
    await wrapper.get('[aria-label="Fermer"]').trigger('click')
    await flushPromises()
    expect(closings()).toHaveLength(1)

    await wrapper
      .findAll('button')
      .find(button => button.text() === 'Annuler')
      .trigger('click')
    await flushPromises()
    expect(closings()).toHaveLength(2)

    document.activeElement.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }),
    )
    await flushPromises()
    expect(closings()).toHaveLength(3)
  })
})

describe('every window of the portal administration', () => {
  const sources = import.meta.glob('@/components/portal/admin/**/*.vue', {
    query: '?raw',
    import: 'default',
    eager: true,
  })
  const typedFields = source =>
    [...source.matchAll(/<(?:textarea|input)\b[^>]*>/g)]
      .map(([tag]) => tag)
      .filter(tag => !/type="(?:checkbox|radio)"|\sreadonly\b/.test(tag))

  it('closes on a click beside it only when nothing is typed in it', () => {
    const files = Object.entries(sources)
    expect(files.length).toBeGreaterThan(40)
    const losing = files
      .filter(([, source]) => /@(?:click|mousedown|pointerdown)\.self/.test(source))
      .filter(([, source]) => typedFields(source).length)
      .map(([file]) => file)
    expect(losing).toEqual([])
  })
})
