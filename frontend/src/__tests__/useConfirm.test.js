/**
 * One confirmation on screen at a time: another one asked meanwhile waits
 * its turn instead of cancelling it, and the same one asked again (a double
 * click) is answered "no" at once. A waiting prompt cannot be accepted the
 * instant it appears, so a double click never answers it unread.
 */
import { describe, it, expect, afterEach, beforeEach, vi } from 'vitest'
import { nextTick } from 'vue'
import { QUEUED_PROMPT_GUARD_MS, useConfirm, _useConfirmState } from '@/composables/useConfirm'

const confirm = useConfirm()
let clock = Date.now()
const { state, accept, cancel, tick } = _useConfirmState()

// Shows the waiting prompt and lets its guard run out.
async function showNext() {
  await nextTick()
  vi.advanceTimersByTime(QUEUED_PROMPT_GUARD_MS)
}

describe('useConfirm', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    // Each test long after the last answer of the one before.
    vi.setSystemTime((clock += 60_000))
  })
  afterEach(async () => {
    while (state.value.open) {
      cancel()
      await nextTick()
    }
    vi.useRealTimers()
  })

  it('returns a promise', () => {
    const prompt = confirm({ title: 'Anything?' })

    expect(prompt).toBeInstanceOf(Promise)
  })

  it('lets a second prompt wait for the first to be answered', async () => {
    const deleteRowB = confirm({ title: 'Delete B?', variant: 'danger' })
    const forceRowA = confirm({ title: 'Mark A available anyway?', variant: 'warn' })
    expect(state.value.title).toBe('Delete B?')

    accept()
    expect(await deleteRowB).toBe(true)
    await showNext()
    expect(state.value).toMatchObject({ open: true, title: 'Mark A available anyway?' })

    cancel()
    expect(await forceRowA).toBe(false)
    expect(state.value.open).toBe(false)
  })

  it('cannot be accepted before the line it waits for is there', async () => {
    let give
    const text = new Promise(resolve => (give = resolve))
    const answer = confirm({ title: 'Delete?', detail: { pending: 'Counting…', text } })
    accept()
    expect(state.value).toMatchObject({ open: true, detail: 'Counting…', pending: true })

    give('3 files')
    await text
    expect(state.value).toMatchObject({ detail: '3 files', pending: false })

    accept()
    expect(await answer).toBe(true)
  })

  it('answers "no" at once to the same prompt asked twice', async () => {
    const first = confirm({ title: 'Delete?', variant: 'danger' })
    expect(await confirm({ title: 'Delete?', variant: 'danger' })).toBe(false)

    accept()
    expect(await first).toBe(true)
  })

  it('tells two prompts apart by the list they show', async () => {
    const first = confirm({ title: 'Delete?', items: ['a.mkv'] })
    const twice = confirm({ title: 'Delete?', items: ['a.mkv'] })
    const other = confirm({ title: 'Delete?', items: ['b.mkv'] })
    expect(state.value.items).toEqual(['a.mkv'])
    expect(await twice).toBe(false)

    accept()
    expect(await first).toBe(true)
    await showNext()
    expect(state.value.items).toEqual(['b.mkv'])
    cancel()
    expect(await other).toBe(false)
  })

  it('ignores a double click that would accept the waiting prompt unread', async () => {
    const first = confirm({ title: 'Delete B?', variant: 'danger' })
    let secondAnswer = null
    confirm({ title: 'Mark A available anyway?', variant: 'warn' }).then(v => {
      secondAnswer = v
    })

    accept()
    await first
    await nextTick()
    accept() // second click of the double click
    await nextTick()

    expect(state.value).toMatchObject({ open: true, title: 'Mark A available anyway?' })
    expect(secondAnswer).toBeNull()

    vi.advanceTimersByTime(QUEUED_PROMPT_GUARD_MS)
    accept()
    await nextTick()
    expect(secondAnswer).toBe(true)
  })

  it('ignores a double click that would accept the question asked by the answer', async () => {
    const answers = []
    const asking = (async () => {
      answers.push(await confirm({ title: 'Take Bob off?', variant: 'danger' }))
      answers.push(await confirm({ title: 'Delete his 500 titles?' }))
    })()

    accept()
    await nextTick()
    await nextTick()
    expect(state.value.title).toBe('Delete his 500 titles?')
    accept() // second click of the double click
    await nextTick()
    expect(answers).toEqual([true])

    vi.advanceTimersByTime(QUEUED_PROMPT_GUARD_MS)
    accept()
    await asking
    expect(answers).toEqual([true, true])
  })

  it.each([
    [accept, true],
    [cancel, false],
  ])('says how the box under the question was left', async (answer, answered) => {
    const option = { label: 'Their titles too', checked: false }
    const asked = confirm({ title: 'Take Bob off?', option })
    expect(state.value).toMatchObject({ option: 'Their titles too', optionChecked: false })

    tick(true)
    answer()

    expect(await asked).toBe(answered)
    expect(option.checked).toBe(true)
    await nextTick()
    confirm({ title: 'Another one?' })
    expect(state.value).toMatchObject({ option: '', optionChecked: false })
  })

  it('queues a prompt asked by the caller that was just answered', async () => {
    const first = confirm({ title: 'First?' })
    const second = confirm({ title: 'Second?' })

    accept()
    await first
    const third = confirm({ title: 'Third?' })
    await showNext()
    expect(state.value.title).toBe('Second?')

    accept()
    expect(await second).toBe(true)
    await showNext()
    expect(state.value.title).toBe('Third?')
    accept()
    expect(await third).toBe(true)
  })
})
