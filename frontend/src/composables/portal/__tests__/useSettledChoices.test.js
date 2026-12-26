/**
 * No answer leaves by accident: a tap meant for what stood there before, a slow finger, a key
 * held down. One that starts once the choices stand still always does.
 */
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { POLL_SETTLE_MS } from '@/constants/polls'
import { useSettledChoices } from '../useSettledChoices'

const OPENED = 1000
const SETTLED = OPENED + POLL_SETTLE_MS

let wrapper, api, resized, watched, frames
const sent = vi.fn()
const unfolded = vi.fn()

/** The window draws what it holds, at this time. */
function draw(at) {
  while (frames.length) frames.shift()(at)
}
function at(time, type, target, init) {
  const event = new Event(type, { bubbles: true, cancelable: true })
  Object.defineProperty(event, 'timeStamp', { value: time })
  Object.assign(event, init)
  wrapper.get(target).element.dispatchEvent(event)
}
const tap = (down, up, target = '.ppl-chip') => {
  at(down, 'pointerdown', target)
  at(up, 'click', target)
}

beforeEach(() => {
  vi.clearAllMocks()
  frames = []
  vi.stubGlobal('requestAnimationFrame', callback => frames.push(callback))
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(callback) {
        resized = callback
      }
      observe(element) {
        watched = element
      }
      disconnect() {}
    },
  )
  wrapper = mount(
    defineComponent({
      setup() {
        const rootRef = ref(null)
        api = useSettledChoices(rootRef)
        return () =>
          h('main', [
            h(
              'section',
              {
                ref: rootRef,
                onPointerdownCapture: api.notePress,
                onKeydownCapture: api.notePress,
                onClickCapture: api.dropEarly,
              },
              [
                h('button', { class: 'ppl-chip', onClick: sent }),
                h('button', { type: 'submit', onClick: sent }),
                h('button', { class: 'row', type: 'button', onClick: unfolded }),
              ],
            ),
          ])
      },
    }),
  )
  resized() // as soon as it is watched
  draw(OPENED)
  // Vue lets go of an event of the very millisecond its listener was put on.
  vi.setSystemTime(Date.now() + 1000)
})
afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('takes no answer while the window opens, then takes the first tap', () => {
  tap(OPENED + 100, OPENED + 180)
  tap(OPENED + 100, OPENED + 180, '[type="submit"]')
  expect(sent).not.toHaveBeenCalled()
  tap(SETTLED, SETTLED + 80)
  expect(sent).toHaveBeenCalledOnce()
})

it('keeps the browser from sending the form, which needs no listener for that', () => {
  const early = new Event('click', { bubbles: true, cancelable: true })
  Object.defineProperty(early, 'timeStamp', { value: OPENED + 180 })
  wrapper.get('[type="submit"]').element.dispatchEvent(early)
  expect(early.defaultPrevented).toBe(true)
})

it('lets everything else be pressed meanwhile', () => {
  tap(OPENED + 100, OPENED + 180, '.row')
  expect(unfolded).toHaveBeenCalledOnce()
})

it('counts a slow finger from where it came down', () => {
  tap(SETTLED - 100, SETTLED + 300)
  expect(sent).not.toHaveBeenCalled()
  tap(SETTLED + 400, SETTLED + 900)
  expect(sent).toHaveBeenCalledOnce()
})

it('waits again when a text folds above, or when choices come up in the same room', () => {
  expect(watched).toBe(wrapper.element)
  resized()
  tap(SETTLED + 1000, SETTLED + 1050) // not drawn yet
  draw(SETTLED + 1100)
  tap(SETTLED + 1300, SETTLED + 1350)
  api.noteMove()
  draw(SETTLED + 3000)
  tap(SETTLED + 3100, SETTLED + 3150)
  expect(sent).not.toHaveBeenCalled()
})

it('sends nothing for a key held since before, and one answer for a slow press of the space bar', () => {
  at(SETTLED + 10, 'keydown', '.ppl-chip', { key: 'Enter', repeat: true })
  at(SETTLED + 10, 'click', '.ppl-chip')
  expect(sent).not.toHaveBeenCalled()
  at(SETTLED + 500, 'keydown', '.ppl-chip', { key: ' ' })
  at(SETTLED + 1000, 'keydown', '.ppl-chip', { key: ' ', repeat: true })
  at(SETTLED + 1100, 'click', '.ppl-chip')
  expect(sent).toHaveBeenCalledOnce()
})

it('hears a screen reader, which clicks without a press', () => {
  tap(OPENED + 100, OPENED + 180)
  at(SETTLED + 10, 'click', '.ppl-chip')
  expect(sent).toHaveBeenCalledOnce()
})
