/** A title counts as seen once it was on screen, and not because it was drawn past the edge of a window that scrolls. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { useTitlesOnScreen } from '@/composables/portal/useTitlesOnScreen'

let appear
let isWatching
const say = vi.fn()

beforeEach(() => {
  say.mockClear()
  isWatching = false
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(told) {
        appear = entries => told(entries)
      }
      observe() {
        isWatching = true
      }
      disconnect() {
        isWatching = false
      }
    },
  )
})
afterEach(() => vi.unstubAllGlobals())

const shown = ref([1, 2, 3])
const list = () =>
  mount({
    setup() {
      const titleOf = useTitlesOnScreen(say)
      return () => shown.value.map(id => h('h3', { key: id, ref: titleOf(id) }, `News ${id}`))
    },
  })
const onScreen = (wrapper, ...indexes) =>
  appear(
    wrapper
      .findAll('h3')
      .map(({ element }, i) => ({ target: element, isIntersecting: indexes.includes(i) })),
  )

describe('useTitlesOnScreen', () => {
  it('says those that come on screen, once each, and nothing of the others', async () => {
    const wrapper = list()
    expect(say).not.toHaveBeenCalled()
    onScreen(wrapper, 0)
    onScreen(wrapper, 0, 1)
    expect(say.mock.calls).toEqual([[[1]], [[2]]])
    shown.value = [1, 2, 3, 4]
    await wrapper.vm.$nextTick()
    onScreen(wrapper, 3)
    expect(say.mock.calls.at(-1)).toEqual([[4]])
    wrapper.unmount()
    expect(isWatching).toBe(false)
  })

  it('counts all that is drawn where a browser cannot tell, in one go', async () => {
    vi.stubGlobal('IntersectionObserver', undefined)
    shown.value = [1, 2]
    const wrapper = list()
    await wrapper.vm.$nextTick()
    expect(say.mock.calls).toEqual([[[1, 2]]])
  })
})
