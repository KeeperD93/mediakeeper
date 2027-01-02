/** A question asked by the answer to the one before is not answered by its double click. */
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

import i18n from '@/i18n'
import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'
import { QUEUED_PROMPT_GUARD_MS, useConfirm } from '@/composables/useConfirm'

const confirm = useConfirm()
let dialog

beforeEach(() => {
  vi.useFakeTimers()
  dialog = mount(MkConfirmDialog, { global: { plugins: [i18n] }, attachTo: document.body })
})
afterEach(async () => {
  document.querySelector('.mk-confirm-btn-cancel')?.click()
  await flushPromises()
  dialog.unmount()
  vi.useRealTimers()
})

const yes = {
  click: () => document.querySelector('.mk-confirm-btn-confirm').click(),
  Enter: () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' })),
}

it.each(['click', 'Enter'])('%s twice accepts the first question only', async how => {
  const answers = []
  const asking = (async () => {
    answers.push(await confirm({ title: 'Take Bob off?', variant: 'danger' }))
    answers.push(await confirm({ title: 'Delete his 500 titles?' }))
  })()
  await flushPromises()

  yes[how]()
  await flushPromises()
  expect(document.querySelector('.mk-confirm-title').textContent).toContain('500 titles')
  yes[how]()
  await flushPromises()
  expect(answers).toEqual([true])

  vi.advanceTimersByTime(QUEUED_PROMPT_GUARD_MS)
  yes[how]()
  await asking
  expect(answers).toEqual([true, true])
})

it.each([
  ['click', () => document.body.click()],
  ['key', () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))],
])('one asked by another %s is answered at once', async (_, gesture) => {
  const first = confirm({ title: 'Close without saving?' })
  await flushPromises()
  document.querySelector('.mk-confirm-btn-cancel').click()
  expect(await first).toBe(false)

  gesture()
  const second = confirm({ title: 'Close without saving?' })
  await flushPromises()
  yes.click()

  expect(await second).toBe(true)
})

it('the box under the question is read with the answer', async () => {
  const option = { label: 'Their titles too', checked: false }
  const asked = confirm({ title: 'Take Bob off?', option })
  await flushPromises()

  document.querySelector('.mk-confirm-option input').click()
  await flushPromises()
  yes.click()

  expect([await asked, option.checked]).toEqual([true, true])
})

it('the question says something else once the box under it is ticked', async () => {
  const ticked = {
    title: 'Delete?',
    message: 'Gone for good.',
    items: ['B'],
    confirmLabel: 'Delete',
  }
  const option = { label: 'Right away', checked: false, ticked }
  confirm({
    title: 'To the trash?',
    message: '30 days.',
    items: ['A'],
    confirmLabel: 'To it',
    option,
  })
  await flushPromises()
  const box = document.querySelector('.mk-confirm-option input')
  const said = () =>
    ['title', 'message', 'items', 'btn-confirm'].map(part =>
      document.querySelector(`.mk-confirm-${part}`).textContent.trim(),
    )
  const before = ['To the trash?', '30 days.', 'A', 'To it']
  expect(said()).toEqual(before)

  box.click()
  await flushPromises()
  expect(said()).toEqual(['Delete?', 'Gone for good.', 'B', 'Delete'])

  box.click()
  await flushPromises()
  expect(said()).toEqual(before)
})
