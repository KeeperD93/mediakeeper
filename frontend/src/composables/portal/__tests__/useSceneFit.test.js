import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'
import { useSceneFit } from '@/composables/portal/useSceneFit'

let wrapper
/** The scale of a scene of `body` in a page of `page`, 160 px of it taken by the two bars. */
function fitOf(page, body, options) {
  const sizes = {
    clientWidth: el => (el.className === 'scene' ? page[0] : 0),
    clientHeight: el => (el.className === 'scene' ? page[1] : 0),
    offsetWidth: el => (el.className === 'body' ? body[0] : 0),
    offsetHeight: el => (el.className === 'body' ? body[1] : 0),
  }
  for (const [name, read] of Object.entries(sizes)) {
    vi.spyOn(HTMLElement.prototype, name, 'get').mockImplementation(function () {
      return read(this)
    })
  }
  let fit
  wrapper = mount({
    setup() {
      const scene = ref(null)
      const inside = ref(null)
      fit = useSceneFit(scene, inside, options)
      return { scene, inside }
    },
    template:
      '<div ref="scene" class="scene" style="padding: 76px 0 84px"><p ref="inside" class="body" /></div>',
  })
  return Number(fit.value.toFixed(2))
}
afterEach(() => {
  wrapper.unmount()
  vi.restoreAllMocks()
})

describe('useSceneFit', () => {
  it('leaves a scene as it was made on an ordinary screen', () => {
    expect(fitOf([1366, 768], [1040, 500])).toBe(1)
    expect(fitOf([375, 667], [343, 400])).toBe(1)
  })

  it('grows with a wide one, never past its height nor its width', () => {
    expect(fitOf([2560, 1325], [1040, 500])).toBe(1.9)
    expect(fitOf([1920, 1080], [1040, 400])).toBe(1.55)
    expect(fitOf([3840, 1600], [1040, 400])).toBe(2.85)
    // As tall as there is room, some air left.
    expect(fitOf([2560, 1325], [1040, 800])).toBe(1.35)
  })

  it('shrinks a scene taller than the room, whatever its width', () => {
    expect(fitOf([360, 560], [328, 500])).toBe(0.8)
    expect(fitOf([2560, 660], [1040, 1000])).toBe(0.5)
  })

  it('never grows one that follows the screen by itself', () => {
    expect(fitOf([2560, 1325], [2520, 600], { growing: false })).toBe(1)
  })
})
