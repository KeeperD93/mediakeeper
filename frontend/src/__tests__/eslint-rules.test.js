import { ESLint } from 'eslint'
import { beforeAll, describe, expect, it } from 'vitest'

const eslint = new ESLint()

/** The house rules a component breaks, with the settings of the project. */
async function broken(template, script = '') {
  const code = `<template>\n  ${template}\n</template>\n\n<script setup>\n${script}\n</script>\n`
  const [{ messages }] = await eslint.lintText(code, { filePath: 'src/components/Example.vue' })
  return messages.map(({ ruleId }) => ruleId).filter(rule => rule?.startsWith('mediakeeper/'))
}

// The first run loads the settings of the project and each of its plugins: on a busy machine
// that outlasts the five seconds a test is given.
beforeAll(() => broken('<p />'), 30_000)

describe('dialog-focus-trap', () => {
  const REFUSED = ['mediakeeper/dialog-focus-trap']
  const TRAP = 'useFocusTrap({ active, containerRef })'

  it('refuses a window that lets the keyboard out', async () => {
    expect(await broken('<div role="dialog" aria-modal="true" />')).toEqual(REFUSED)
    expect(await broken('<div v-if="open"><p role="alertdialog" /></div>')).toEqual(REFUSED)
    // Imported and never called: nothing holds the keyboard.
    const unused = "import { useFocusTrap } from '@/composables/useFocusTrap'"
    expect(await broken('<div role="dialog" />', unused)).toEqual(REFUSED)
  })

  it('accepts one that keeps it, and what is no window', async () => {
    expect(await broken('<div role="dialog" aria-modal="true" />', TRAP)).toEqual([])
    expect(await broken('<div role="menu" />')).toEqual([])
    expect(await broken('<p>role="dialog"</p>')).toEqual([])
  })
})

describe('select-chevron', () => {
  const REFUSED = ['mediakeeper/select-chevron']

  it('refuses a list that keeps the native arrow', async () => {
    expect(await broken('<select v-model="size" class="ex-select" />')).toEqual(REFUSED)
    // The class of a child does not count.
    const child = '<select><option class="mk-select-chevron" /></select>'
    expect(await broken(child)).toEqual(REFUSED)
  })

  it('accepts the shared one, and a list without an arrow', async () => {
    expect(await broken('<select class="ex-select mk-select-chevron" />')).toEqual([])
    expect(await broken(`<select :class="['mk-select-chevron', { wide }]" />`)).toEqual([])
    expect(await broken('<select v-model="sizes" multiple class="ex-select" />')).toEqual([])
  })
})
