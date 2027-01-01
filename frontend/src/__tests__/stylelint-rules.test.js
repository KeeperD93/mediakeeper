import path from 'node:path'
import stylelint from 'stylelint'
import { beforeAll, describe, expect, it } from 'vitest'

/** The house rules a style sheet breaks, with the settings of the project. */
async function broken(code, codeFilename = 'src/assets/styles/example.css') {
  const { results } = await stylelint.lint({ code, codeFilename: path.resolve(codeFilename) })
  return results[0].warnings.map(({ rule }) => rule).filter(rule => rule.startsWith('mediakeeper/'))
}

const css = value => `.example {\n  ${value};\n}\n`

// The first run loads the settings of the project and each of its plugins: on a busy machine
// that outlasts the five seconds a test is given.
beforeAll(() => broken(css('margin: 0')), 30_000)

describe('hover-gated', () => {
  const HOVER = '.example:hover {\n  opacity: 0.8;\n}\n'
  const REFUSED = ['mediakeeper/hover-gated']
  const under = query => `@media ${query} {\n  ${HOVER}}\n`

  it('refuses a hover effect a tap would leave on', async () => {
    expect(await broken(HOVER)).toEqual(REFUSED)
    expect(await broken(under('(min-width: 1024px)'))).toEqual(REFUSED)
    // Any of the two queries is enough: a wide touch screen passes.
    expect(await broken(under('(hover: hover), (min-width: 1024px)'))).toEqual(REFUSED)
    expect(await broken(under('not (hover: hover)'))).toEqual(REFUSED)
    expect(await broken('.example:hover,\n.example.active {\n  opacity: 0.8;\n}\n')).toEqual(
      REFUSED,
    )
    expect(await broken(`<style>\n${HOVER}</style>\n`, 'src/views/Example.vue')).toEqual(REFUSED)
  })

  it('accepts one kept for the devices that have a pointer', async () => {
    expect(await broken(under('(hover: hover)'))).toEqual([])
    expect(await broken(under('(hover: hover) and (min-width: 768px)'))).toEqual([])
    expect(await broken(`@media (min-width: 768px) {\n${under('(hover: hover)')}}\n`)).toEqual([])
  })

  it('accepts a rule that only undoes the effect', async () => {
    expect(await broken('.example:hover {\n  transform: none;\n}\n')).toEqual([])
    expect(await broken(under('(hover: none)'))).toEqual([])
    expect(await broken('.example:hover {\n  transform: none;\n  opacity: 1;\n}\n')).toEqual(
      REFUSED,
    )
  })

  it('leaves alone what a tap does not reach, and the desktop-only module', async () => {
    expect(await broken('.a::-webkit-scrollbar-thumb:hover {\n  width: 6px;\n}\n')).toEqual([])
    expect(await broken('.a:-webkit-autofill:hover {\n  opacity: 1;\n}\n')).toEqual([])
    expect(await broken(HOVER, 'src/assets/mediamanager.css')).toEqual([])
    expect(await broken(HOVER, 'src/assets/styles/move-modal.css')).toEqual([])
  })
})

describe('no-transition-all', () => {
  const REFUSED = ['mediakeeper/no-transition-all']

  it('refuses to animate every property', async () => {
    expect(await broken(css('transition: all var(--duration-fast)'))).toEqual(REFUSED)
    expect(await broken(css('transition: opacity 0.2s, all 0.3s'))).toEqual(REFUSED)
    expect(await broken(css('transition: 0.2s all ease'))).toEqual(REFUSED)
    expect(await broken(css('transition-property: all'))).toEqual(REFUSED)
    expect(await broken(css('transition: all 0.2s'), 'src/assets/mediamanager.css')).toEqual(
      REFUSED,
    )
  })

  it('accepts named ones', async () => {
    expect(await broken(css('transition: opacity var(--duration-fast)'))).toEqual([])
    expect(await broken(css('transition: var(--transition-color)'))).toEqual([])
    expect(await broken(css('transition: none'))).toEqual([])
  })
})

describe('no-raw-color', () => {
  const REFUSED = ['mediakeeper/no-raw-color']

  it('refuses a colour written outside the token sheets', async () => {
    for (const value of [
      'color: #fff',
      'color: white',
      'background: rgb(255, 255, 255, 0.06)',
      'border: 1px solid rgb(99 102 241 / 20%)',
      'background: color-mix(in srgb, #ef4444 20%, transparent)',
      'background: var(--card-tint, #818cf8)',
      '--card-tint: #818cf8',
      'background: linear-gradient(90deg, #fff, transparent), #818cf8',
      'border-color: rgb(0, 0, 1)',
    ]) {
      expect(await broken(css(value)), value).toEqual(REFUSED)
    }
    expect(await broken(css('color: #fff'), 'src/styles/main.css')).toEqual(REFUSED)
  })

  it('accepts a token, a keyword and what is not a colour', async () => {
    for (const value of [
      'color: var(--text-primary)',
      'background: rgb(var(--accent-rgb), 0.12)',
      'border-color: transparent',
      'color: currentcolor',
      'fill: url("#fade")',
      'background-image: url("data:image/svg+xml,%3Csvg fill=%27#fff%27/%3E")',
      'content: "#fff"',
      'animation: gold 2s',
      'transition: background var(--duration-fast)',
    ]) {
      expect(await broken(css(value)), value).toEqual([])
    }
  })

  it('leaves alone shadows, gradients, masks, veils and drawn effects', async () => {
    for (const value of [
      'box-shadow: 0 1px 2px rgb(99, 102, 241, 0.3)',
      'filter: drop-shadow(0 0 4px #fbbf24)',
      'background: linear-gradient(90deg, #fff, rgb(255, 255, 255, 0.1)), var(--surface-1)',
      'mask-image: linear-gradient(#fff, transparent)',
      'background: #000',
      'background: rgb(0, 0, 0, 0.55)',
      'background: rgb(0 0 0 / 55%)',
      'background: rgb(0, 0, 0, var(--veil))',
    ]) {
      expect(await broken(css(value)), value).toEqual([])
    }
    const registered = '@property --example {\n  initial-value: #818cf8;\n}\n'
    expect(await broken(registered)).toEqual([])
    for (const drawing of ['trophy-example-fx', 'cinema-room-stage']) {
      const sheet = `src/assets/styles/portal/${drawing}.css`
      expect(await broken(css('background: #38bdf8'), sheet), sheet).toEqual([])
    }
  })

  it('accepts it where the tokens are declared', async () => {
    const token = ':root {\n  --example: #818cf8;\n}\n'
    expect(await broken(token, 'src/styles/tokens/_colors.css')).toEqual([])
    expect(await broken(token, 'src/styles/portal/tokens/_colors.css')).toEqual([])
    expect(await broken(token, 'src/styles/main.css')).toEqual([])
  })
})

describe('no-token-fallback', () => {
  const REFUSED = ['mediakeeper/no-token-fallback']

  it('refuses a value copied behind a token, and counts its colour once', async () => {
    expect(await broken(css('border-radius: var(--radius-btn, 8px)'))).toEqual(REFUSED)
    expect(await broken(css('color: var(--portal-accent, #4338ca)'))).toEqual(REFUSED)
    expect(await broken(css('color: rgb(var(--accent-rgb, 99, 102, 241), 0.4)'))).toEqual(REFUSED)
    expect(await broken(css('color: var(--card-tint, var(--accent-500, #6366f1))'))).toEqual(
      REFUSED,
    )
  })

  it('accepts the default of a local property, and another token', async () => {
    expect(await broken(css('min-width: var(--card-min, 180px)'))).toEqual([])
    expect(await broken(css('color: var(--card-tint, var(--accent-500))'))).toEqual([])
    expect(await broken(css('color: var(--accent-400, var(--accent-500))'))).toEqual([])
  })
})

describe('known-breakpoints', () => {
  const at = query => broken(`@media ${query} {\n${css('opacity: 1')}}\n`)

  it('refuses an invented width', async () => {
    const refused = ['mediakeeper/known-breakpoints']
    expect(await at('(max-width: 900px)')).toEqual(refused)
    expect(await at('(min-width: 641px)')).toEqual(refused)
    expect(await at('(min-width: 767px)')).toEqual(refused)
    expect(await at('(width >= 900px)')).toEqual(refused)
    expect(await at('(min-width: 48em)')).toEqual(refused)
    expect(await at('(min-width: 768px) and (max-width: 860px)')).toEqual(refused)
  })

  it('accepts those of the project, and the pixel before', async () => {
    expect(await at('(min-width: 480px)')).toEqual([])
    expect(await at('(max-width: 767px)')).toEqual([])
    expect(await at('(max-width: 767.98px)')).toEqual([])
    expect(await at('(768px <= width < 1024px)')).toEqual([])
    expect(await at('(min-width: 1px) and (max-width: 767px)')).toEqual([])
  })

  it('leaves alone what is no page width', async () => {
    expect(await at('(max-height: 820px)')).toEqual([])
    expect(await at('(min-aspect-ratio: 21/9)')).toEqual([])
    expect(await broken(`@container card (min-width: 800px) {\n${css('opacity: 1')}}\n`)).toEqual(
      [],
    )
  })
})
