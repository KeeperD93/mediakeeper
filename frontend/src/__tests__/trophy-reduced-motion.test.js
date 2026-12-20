/**
 * Every looping effect of the trophy grid and of the secret-trophy variants must be
 * neutralised under `prefers-reduced-motion: reduce`. The stylesheets are read as text
 * because jsdom evaluates no media query: what is pinned here is that each animated
 * selector is listed in its sheet's reduce block, so an effect added later cannot ship
 * without one.
 */
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const __dirname = dirname(fileURLToPath(import.meta.url))
const REDUCE_AT = '@media (prefers-reduced-motion: reduce)'
const SHEETS = ['trophy-grid.css', 'trophy-secret-fx-base.css']

function sheet(name) {
  const path = resolve(__dirname, '../assets/styles/portal', name)
  // Comments would otherwise be read as part of the selector that follows them.
  const css = readFileSync(path, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')
  const cut = css.indexOf(REDUCE_AT)
  return {
    css,
    base: cut === -1 ? css : css.slice(0, cut),
    reduce: cut === -1 ? '' : css.slice(cut),
  }
}

function rules(css) {
  return [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, selector, body]) => ({
    selector: selector
      .trim()
      .split(/\s*,\s*/)
      .map(one => one.replace(/\s+/g, ' ').trim()),
    body,
  }))
}

function animated(css) {
  return rules(css)
    .filter(({ selector, body }) => !selector[0].startsWith('@') && /animation\s*:/.test(body))
    .flatMap(({ selector }) => selector)
}

function stopped(reduce) {
  return rules(reduce)
    .filter(({ body }) => /animation\s*:\s*none/.test(body))
    .flatMap(({ selector }) => selector)
}

/** The rule written for this selector alone, past the group that stops the motion. */
function ownRule(css, selector) {
  return rules(css).find(({ selector: one }) => one.length === 1 && one[0] === selector)?.body
}

describe.each(SHEETS)('%s under reduced motion', name => {
  it('stops every looping effect it declares', () => {
    const { base, reduce } = sheet(name)
    expect(reduce, 'the sheet has no reduced-motion block').not.toBe('')
    const left = animated(base).filter(selector => !stopped(reduce).includes(selector))
    expect(left, 'animated selectors left running under reduce').toEqual([])
  })

  it('declares the block once, after the rules it answers for', () => {
    const { css } = sheet(name)
    expect(css.split(REDUCE_AT)).toHaveLength(2)
  })
})

describe('what the trophies keep showing once their motion is off', () => {
  it("holds a locked secret's icon at the middle of its pulse, not at full light", () => {
    const { reduce } = sheet('trophy-grid.css')
    const icon = ownRule(reduce, '.gc-trophy--secret .gc-trophy-icon-wrap')
    expect(icon).toMatch(/opacity:\s*0\.45/)
  })

  it('answers the pointer by the shadow of a card that no longer lifts', () => {
    const { reduce } = sheet('trophy-grid.css')
    expect(ownRule(reduce, '.gc-trophy:hover')).toMatch(/transform:\s*none/)
    expect(ownRule(reduce, '.gc-trophy')).toMatch(/transition:\s*box-shadow/)
  })

  it('leaves a night star visible where its base state would glare', () => {
    const { reduce } = sheet('trophy-secret-fx-base.css')
    expect(ownRule(reduce, '.gc-nightstar')).toMatch(/opacity:\s*0\.4/)
  })
})
