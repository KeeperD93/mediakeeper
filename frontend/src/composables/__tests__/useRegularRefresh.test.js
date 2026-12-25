/** A screen read again at intervals: only while somebody looks at it. */
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { useRegularRefresh } from '../useRegularRefresh'

const read = vi.fn()
let hidden = false
let wrapper

function setHidden(value) {
  hidden = value
  document.dispatchEvent(new Event('visibilitychange'))
}

beforeEach(() => {
  vi.useFakeTimers()
  read.mockClear()
  hidden = false
  vi.spyOn(document, 'hidden', 'get').mockImplementation(() => hidden)
  wrapper = mount({ setup: () => useRegularRefresh(read, 1000), template: '<p />' })
})
afterEach(() => {
  wrapper.unmount()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

it('reads at each interval, and no more once the screen is gone', () => {
  vi.advanceTimersByTime(2000)
  expect(read).toHaveBeenCalledTimes(2)
  wrapper.unmount()
  setHidden(false)
  vi.advanceTimersByTime(5000)
  expect(read).toHaveBeenCalledTimes(2)
})

it('asks nothing for a hidden page, and reads at once when it comes back', () => {
  setHidden(true)
  vi.advanceTimersByTime(5000)
  expect(read).not.toHaveBeenCalled()
  setHidden(false)
  expect(read).toHaveBeenCalledTimes(1)
  vi.advanceTimersByTime(1000)
  expect(read).toHaveBeenCalledTimes(2)
})
