import path from 'node:path'
import stylelint from 'stylelint'
import { describe, expect, it } from 'vitest'

/** The house rules a style sheet breaks, with the settings of the project. */
async function broken(code, codeFilename = 'src/assets/styles/example.css') {
  const { results } = await stylelint.lint({ code, codeFilename: path.resolve(codeFilename) })
  return results[0].warnings.map(({ rule }) => rule).filter(rule => rule.startsWith('mediakeeper/'))
}

const css = value => `.example {\n  ${value};\n}\n`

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
