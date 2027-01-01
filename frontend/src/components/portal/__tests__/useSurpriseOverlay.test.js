import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { createApp } from 'vue'
import { flushPromises } from '@vue/test-utils'

const { apiGet, showToast } = vi.hoisted(() => ({ apiGet: vi.fn(), showToast: vi.fn() }))

vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/portal/useTrailer', () => ({
  useTrailer: () => ({ trailer: { value: null }, resolve: vi.fn(), clear: vi.fn() }),
}))

import { useSurpriseOverlay } from '@/components/portal/useSurpriseOverlay.js'
import { surpriseGrid } from '@/components/portal/surpriseGrid.js'

let app
let answers

function open() {
  let overlay
  app = createApp({
    setup() {
      overlay = useSurpriseOverlay(vi.fn())
      return () => null
    },
  })
  app.mount(document.createElement('div'))
  return overlay
}

const titles = (...names) => ({ items: names.map(title => ({ title })) })
const shown = overlay => overlay.pool.value.map(item => item.title)

beforeEach(() => {
  answers = []
  showToast.mockClear()
  apiGet.mockReset().mockImplementation(
    url =>
      new Promise((resolve, reject) => {
        answers.push({ kind: new URL(url, 'http://x').searchParams.get('kind'), resolve, reject })
      }),
  )
})

afterEach(() => app.unmount())

describe('the titles of the open tab', () => {
  it('asks for the animated films apart from the films', async () => {
    const overlay = open()
    overlay.selectKind('animation')
    expect(answers.map(answer => answer.kind)).toEqual(['movie', 'animation'])
  })

  it('never draws from the tab left behind', async () => {
    const overlay = open()
    answers[0].resolve(titles('Test Movie'))
    await flushPromises()
    expect(shown(overlay)).toEqual(['Test Movie'])

    overlay.selectKind('tv')
    expect(shown(overlay)).toEqual([])
    expect(overlay.loading.value).toBe(true)
  })

  it('ignores an answer that comes after the tab was changed', async () => {
    const overlay = open()
    overlay.selectKind('tv')
    answers[1].resolve(titles('Test Show'))
    await flushPromises()
    answers[0].resolve(titles('Test Movie'))
    await flushPromises()

    expect(shown(overlay)).toEqual(['Test Show'])
  })

  it('waits for the open tab when the answer of the other one comes first', async () => {
    const overlay = open()
    overlay.selectKind('tv')
    answers[0].resolve(titles('Test Movie'))
    await flushPromises()

    expect(shown(overlay)).toEqual([])
    expect(overlay.loading.value).toBe(true)
  })

  it('says so when the titles cannot be asked for', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const overlay = open()
    answers[0].reject(new Error('http_500'))
    await flushPromises()

    expect(overlay.loading.value).toBe(false)
    expect(showToast).toHaveBeenCalledOnce()
  })
})

describe('the cards of a draw', () => {
  const screens = [
    [296, 400],
    [351, 480],
    [740, 240],
    [738, 800],
    [1200, 560],
    [1200, 870],
  ]

  it.each(screens)('all fit a space of %i by %i, whatever their number', (width, height) => {
    for (let count = 1; count <= 100; count++) {
      const { cell, cols, gap } = surpriseGrid(width, height, count)
      const rows = Math.ceil(count / cols)
      expect(cols * cell + (cols - 1) * gap, `${count} cards`).toBeLessThanOrEqual(width)
      expect(rows * cell * 1.5 + (rows - 1) * gap, `${count} cards`).toBeLessThanOrEqual(height)
      expect(cell, `${count} cards`).toBeGreaterThan(12)
    }
  })

  it('keeps full rows when they cost little', () => {
    expect(surpriseGrid(1200, 870, 50)).toMatchObject({ cols: 10 })
    expect(50 % surpriseGrid(1200, 560, 50).cols).toBe(0)
  })
})
