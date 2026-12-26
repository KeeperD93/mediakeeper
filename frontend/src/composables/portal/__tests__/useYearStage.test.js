/** One scene at a time: by finger, wheel, keyboard, or by itself. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'
import { useYearStage } from '@/composables/portal/useYearStage'
import { YEAR_SCENE_MS } from '@/constants/yearInReview'

let stage
let wrapper
let hidden

beforeEach(() => {
  vi.useFakeTimers()
  hidden = false
  vi.spyOn(document, 'hidden', 'get').mockImplementation(() => hidden)
  const root = ref(null)
  wrapper = mount(
    {
      setup() {
        stage = useYearStage(ref(4), root)
        return { root, ...stage }
      },
      template: `<div>
        <div ref="root" tabindex="-1" @wheel="onWheel" v-on="listeners">
          <button class="inside">1</button><i data-own><b class="owned" /></i><b class="free" />
        </div>
        <button class="window">2</button>
      </div>`,
    },
    { attachTo: document.body },
  )
  wrapper.get('[tabindex]').element.setPointerCapture = vi.fn()
})
afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const press = (key, more = {}) => {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...more })
  ;(document.activeElement ?? document.body).dispatchEvent(event)
  return event
}
const turn = (deltaY, more = {}) => wrapper.get('.inside').trigger('wheel', { deltaY, ...more })
/** A finger that goes down on `on` and moves by `x` and `y`. */
async function swipe(x, y, on = '.free') {
  const at = (clientX, clientY) => ({ clientX, clientY, pointerId: 1, isPrimary: true, button: 0 })
  const target = wrapper.get(on)
  await target.trigger('pointerdown', at(100, 300))
  await target.trigger('pointermove', at(100 + x / 2, 300 + y / 2))
  await target.trigger('pointermove', at(100 + x, 300 + y))
  const dragged = stage.drag.value
  await target.trigger('pointerup', at(100 + x, 300 + y))
  return dragged
}

describe('useYearStage, by keyboard', () => {
  it('goes from scene to scene, and no further than the first and the last', () => {
    for (const key of ['ArrowDown', 'ArrowRight', 'PageDown', 'ArrowDown']) press(key)
    expect([stage.at.value, stage.way.value, stage.isLast.value]).toEqual([3, 1, true])

    for (const key of ['ArrowUp', 'ArrowLeft']) press(key)
    expect([stage.at.value, stage.way.value]).toEqual([1, -1])

    press('End')
    expect(stage.at.value).toBe(3)
    press('Home')
    press('PageUp')
    expect(stage.at.value).toBe(0)
  })

  it('goes on once the button that was pressed is gone, and the focus with it', () => {
    wrapper.get('.inside').element.focus()
    press('ArrowDown')
    wrapper.get('.inside').element.remove()
    expect(document.activeElement).toBe(document.body)
    press('ArrowDown')

    expect(stage.at.value).toBe(2)
  })

  it('leaves its keys to a window open over it, and its shortcuts to the browser', () => {
    wrapper.get('.window').element.focus()
    expect(press('ArrowDown').defaultPrevented).toBe(false)
    wrapper.get('.inside').element.focus()
    expect(press('ArrowLeft', { altKey: true }).defaultPrevented).toBe(false)
    expect(press('a').defaultPrevented).toBe(false)

    expect(stage.at.value).toBe(0)
  })
})

describe('useYearStage, by the wheel', () => {
  it('moves one scene for a turn, however many events it is made of', async () => {
    for (let i = 0; i < 5; i++) await turn(100)
    expect(stage.at.value).toBe(1)

    vi.advanceTimersByTime(900)
    await turn(100)
    vi.advanceTimersByTime(900)
    await turn(-100)
    expect(stage.at.value).toBe(1)
  })

  it('does not take the end of a slide for another turn', async () => {
    for (let size = 300, spent = 0; size > 10; size *= 0.9, spent += 40) {
      await turn(size)
      vi.advanceTimersByTime(40)
      if (spent > 1200) break
    }

    expect(stage.at.value).toBe(1)
  })

  it('lets the browser zoom', async () => {
    await turn(100, { ctrlKey: true })

    expect(stage.at.value).toBe(0)
  })
})

describe('useYearStage, by finger', () => {
  it('drags the scene, then leaves it once it went far enough', async () => {
    expect(await swipe(4, -50)).toBe(-25)
    expect([stage.at.value, stage.drag.value]).toEqual([0, 0])

    await swipe(0, -80)
    expect(stage.at.value).toBe(1)
    await swipe(0, 80)
    expect(stage.at.value).toBe(0)
  })

  it('leaves a finger that goes sideways, or on what answers it itself', async () => {
    expect(await swipe(-90, -70)).toBe(0)
    expect(await swipe(0, -90, '.owned')).toBe(0)

    expect(stage.at.value).toBe(0)
  })
})

describe('useYearStage, by itself', () => {
  it('plays to the last scene, then is no longer playing', () => {
    stage.togglePlay()
    expect(stage.playing.value).toBe(true)
    vi.advanceTimersByTime(3 * YEAR_SCENE_MS)
    expect([stage.at.value, stage.playing.value]).toEqual([3, true])

    vi.advanceTimersByTime(YEAR_SCENE_MS)
    expect([stage.at.value, stage.playing.value]).toEqual([3, false])
  })

  it('stays where it is once paused', () => {
    stage.togglePlay()
    vi.advanceTimersByTime(YEAR_SCENE_MS + 100)
    stage.togglePlay()
    vi.advanceTimersByTime(5 * YEAR_SCENE_MS)

    expect([stage.at.value, stage.playing.value]).toEqual([1, false])
  })

  it('starts again from the first scene when asked on the last one', () => {
    stage.goTo(3)
    stage.togglePlay()
    expect([stage.at.value, stage.playing.value]).toEqual([0, true])

    vi.advanceTimersByTime(YEAR_SCENE_MS)
    expect(stage.at.value).toBe(1)
  })

  it('gives a scene its whole time after a move, and after the page was left', () => {
    stage.togglePlay()
    vi.advanceTimersByTime(YEAR_SCENE_MS - 100)
    press('ArrowDown')
    vi.advanceTimersByTime(YEAR_SCENE_MS - 100)
    expect(stage.at.value).toBe(1)

    hidden = true
    document.dispatchEvent(new Event('visibilitychange'))
    vi.advanceTimersByTime(9 * YEAR_SCENE_MS)
    expect([stage.at.value, stage.playing.value]).toEqual([1, true])

    hidden = false
    document.dispatchEvent(new Event('visibilitychange'))
    vi.advanceTimersByTime(YEAR_SCENE_MS)
    expect(stage.at.value).toBe(2)
  })

  it('stops with the page', () => {
    stage.togglePlay()
    wrapper.unmount()

    expect(vi.getTimerCount()).toBe(0)
  })
})
