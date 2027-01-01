import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'
import { useBubbles } from '@/composables/portal/useBubbles'

let wrapper
let bubbles
const calm = ref(true)

/** The same draw for the same seed: a test that fails, fails again. */
function drawFrom(seed) {
  let state = seed
  vi.spyOn(Math, 'random').mockImplementation(() => {
    state = (state * 16807) % 2147483647
    return state / 2147483647
  })
}

function open({ width, height, shares = [34, 22, 18, 14, 6, 4] }) {
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(width)
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(height)
  wrapper = mount({
    setup() {
      const pool = ref(null)
      bubbles = useBubbles(pool, ref(shares), calm)
      return { pool }
    },
    template: '<ul ref="pool" />',
  })
}
afterEach(() => {
  wrapper.unmount()
  calm.value = true
  vi.restoreAllMocks()
})

describe('useBubbles', () => {
  it.each(
    [
      [343, 373],
      [1040, 430],
      [1040, 313],
    ].flatMap(pool => Array.from({ length: 40 }, (_, i) => [...pool, i + 1])),
  )(
    'comes to rest inside a pool of %i by %i, none over another (draw %i)',
    (width, height, seed) => {
      drawFrom(seed)
      open({ width, height })
      const places = bubbles.places.value

      expect(places).toHaveLength(6)
      for (const [i, { x, y, r }] of places.entries()) {
        expect(r).toBeGreaterThan(20)
        expect(x - r).toBeGreaterThan(-1)
        expect(x + r).toBeLessThan(width + 1)
        expect(y + r).toBeLessThan(height + 1)
        // Under the title, a hair aside.
        expect(y - r).toBeGreaterThan(-height * 0.1)
        for (const other of places.slice(i + 1)) {
          const apart = Math.hypot(other.x - x, other.y - y)
          expect(apart).toBeGreaterThan((r + other.r) * 0.95)
        }
      }
    },
  )

  it('sizes a bubble by its share', () => {
    open({ width: 1040, height: 430 })
    const sizes = bubbles.places.value.map(({ r }) => r)

    expect(sizes).toEqual(sizes.toSorted((a, b) => b - a))
  })

  it('does not move under a finger when nothing should', () => {
    open({ width: 1040, height: 430 })
    const before = JSON.stringify(bubbles.places.value)
    bubbles.toss(0, 10)

    expect(JSON.stringify(bubbles.places.value)).toBe(before)
  })

  it('throws a bubble upwards, then stops computing once all are at rest', async () => {
    vi.useFakeTimers()
    drawFrom(7)
    calm.value = false
    open({ width: 1040, height: 430 })
    await vi.advanceTimersByTimeAsync(20_000)
    expect(vi.getTimerCount()).toBe(0)

    const { y } = bubbles.places.value[0]
    bubbles.toss(0, 10)
    await vi.advanceTimersByTimeAsync(200)
    expect(bubbles.places.value[0].y).toBeLessThan(y - 20)
    await vi.advanceTimersByTimeAsync(20_000)
    expect(vi.getTimerCount()).toBe(0)
    vi.useRealTimers()
  })
})
