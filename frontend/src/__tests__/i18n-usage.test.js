import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import { collectKeys, createKeyFinder, findMissingTexts } from '../../scripts/i18n-usage.mjs'

const TEXTS = [
  'common.open',
  'common.close',
  'movies.errors.notFound',
  'movies.errors.refused',
  'movies.greeting.morningWithName',
  'donation.title',
]
const findMissing = createKeyFinder(TEXTS)
const inScript = source => findMissing(collectKeys(source, { isComponent: false }))
const inComponent = source => findMissing(collectKeys(source, { isComponent: true }))
const inTemplate = template => inComponent(`<template>${template}</template>`)

describe('a key given to the translation', () => {
  it.each([
    ["t('common.open')", "t('common.opened')", 'common.opened'],
    ["te('common.open')", "te('common.opened')", 'common.opened'],
    ["i18n.global.t('common.open')", "i18n.global.t('common.opened')", 'common.opened'],
    // A group is not a text.
    ["t('common.open')", "t('movies.errors')", 'movies.errors'],
    // Not even the first word exists.
    ["t('common.open')", "t('film.title')", 'film.title'],
    [
      "t(a ? 'common.open' : 'common.close')",
      "t(a ? 'common.open' : 'common.shut')",
      'common.shut',
    ],
    ["t(LABELS[a] ?? 'common.open')", "t(LABELS[a] ?? 'common.shut')", 'common.shut'],
  ])('passes %s and refuses %s', (known, unknown, key) => {
    expect(inScript(known)).toEqual([])
    expect(inScript(unknown)).toEqual([key])
  })

  it.each([
    ["$t('common.open')", "$t('common.opened')", 'common.opened'],
    ['$t(`movies.errors.${code}`)', '$t(`movies.failures.${code}`)', 'movies.failures.*'],
    ["$t('movies.errors.' + code)", "$t('movies.failures.' + code)", 'movies.failures.*'],
  ])('reads a template: %s and %s', (known, unknown, key) => {
    for (const wrap of [
      call => `<p>{{ ${call} }}</p>`,
      call => `<p :title="${call}" />`,
      call => `<p @click="a = 1; b = ${call}" />`,
      call => `<ul><li v-for="x in list" :key="x">{{ ${call} }}</li></ul>`,
      call => `<Box v-slot="{ code = 1 }">{{ ${call} }}</Box>`,
    ]) {
      expect(inTemplate(wrap(known))).toEqual([])
      expect(inTemplate(wrap(unknown))).toEqual([key])
    }
  })

  it('reads the keypath of <i18n-t>', () => {
    expect(inTemplate('<i18n-t keypath="common.open" />')).toEqual([])
    expect(inTemplate('<i18n-t keypath="film.title" />')).toEqual(['film.title'])
    expect(inTemplate('<i18n-t :keypath="`film.${a}`" />')).toEqual(['film.*'])
  })
})

describe('a key built from parts', () => {
  it('follows the constants and the prefix helpers of the file', () => {
    const helper = "const k = key => `movies.greeting.${key}`\nconst P = 'movies.errors'\n"
    expect(inScript(`${helper}t(k('morningWithName')); t(\`\${P}.refused\`)`)).toEqual([])
    expect(inScript(`${helper}t(k('evening')); t(\`\${P}.denied\`)`)).toEqual([
      'movies.errors.denied',
      'movies.greeting.evening',
    ])
    expect(inScript(`${helper}t(k(\`\${slot}WithName\`))`)).toEqual([])
    expect(inScript(`${helper}t(k(\`\${slot}Compact\`))`)).toEqual(['movies.greeting.*Compact'])
  })

  it('gives a template the constants of its script', () => {
    const component = suffix =>
      `<script setup>const P = 'movies.errors'</script><template>{{ $t(\`\${P}.${suffix}\`) }}</template>`
    expect(inComponent(component('refused'))).toEqual([])
    expect(inComponent(component('denied'))).toEqual(['movies.errors.denied'])
  })

  it('does not guess when a name means several things', () => {
    expect(inScript("const key = 'mk-theme'; load(key); function show(key) { t(key) }")).toEqual([])
    expect(
      inComponent(
        "<script setup>function save() { const key = 'mk-theme' }</script>" +
          '<template>{{ $t(key) }}</template>',
      ),
    ).toEqual([])
    expect(
      inComponent(
        "<script setup>const key = 'mk-theme'</script>" +
          '<template><p v-for="(key, i) in keys" :key="i">{{ $t(key) }}</p></template>',
      ),
    ).toEqual([])
  })
})

describe('a key kept in a constant', () => {
  it('is checked when its first word is a group of texts', () => {
    expect(inScript("const TABS = [{ labelKey: 'common.open' }]")).toEqual([])
    expect(inScript("const TABS = [{ labelKey: 'common.opened' }]")).toEqual(['common.opened'])
    expect(inTemplate('<Tab label-key="common.opened" />')).toEqual(['common.opened'])
  })

  it('may name a group, whose texts are chosen later', () => {
    expect(inScript("showError(error, 'movies.errors')")).toEqual([])
  })

  it('leaves other strings alone', () => {
    expect(
      inScript("import a from 'common.shared'; read('window.name'); get('/common.json')"),
    ).toEqual([])
    expect(inScript("save({ 'donation.enabled': true })")).toEqual([])
    expect(inScript("// t('common.opened')")).toEqual([])
  })
})

describe('findMissingTexts', () => {
  it('names the file, and skips tests and stories', async () => {
    const root = mkdtempSync(path.join(tmpdir(), 'i18n-usage-'))
    try {
      mkdirSync(path.join(root, 'views', '__tests__'), { recursive: true })
      const source = "t('common.opened')"
      writeFileSync(path.join(root, 'views', 'page.ts'), source)
      writeFileSync(path.join(root, 'views', 'page.stories.ts'), source)
      writeFileSync(path.join(root, 'views', '__tests__', 'page.js'), source)
      expect(await findMissingTexts(root, TEXTS)).toEqual([
        'views/page.ts: no text for "common.opened"',
      ])
    } finally {
      rmSync(root, { recursive: true, force: true })
    }
  })
})
