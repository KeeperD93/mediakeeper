/** How files are named is shared by every administrator: what each browser had kept is given once. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { useNaming } from '@/composables/file-manager/useNaming'
import { saveAnomalyRules } from '@/composables/mediaManagerRules'
import { useToast } from '@/composables/useToast'
import i18n from '@/i18n'
import fr from '@/locales/fr.json'
import { NAMING } from '@/views/__tests__/usualNames'

const { toasts, removeToast } = useToast()
const keep = (key, value) => localStorage.setItem(key, JSON.stringify(value))

let shared
let refusals
let sent

beforeEach(() => {
  shared = { ...NAMING }
  refusals = []
  sent = []
  localStorage.clear()
  i18n.global.locale.value = 'fr'
  toasts.value.forEach(toast => removeToast(toast.id))
  vi.spyOn(console, 'warn').mockImplementation(() => {})
  vi.stubGlobal(
    'fetch',
    vi.fn(async (_url, options) => {
      if (options?.method === 'PUT') {
        const { settings, replaces } = JSON.parse(options.body)
        sent.push(settings)
        expect(replaces).toEqual(shared)
        const refusal = refusals.shift()
        if (refusal) return new Response(JSON.stringify({ detail: refusal }), { status: 400 })
        shared = settings
      }
      return new Response(JSON.stringify(shared))
    }),
  )
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

async function load() {
  const { naming, loadNaming } = useNaming()
  await loadNaming()
  await flushPromises()
  return naming.value
}

/** The sentences of the message, by their keys. */
const message = () => {
  const model = fr.fileManager.model
  const [only, ...others] = toasts.value.map(toast => toast.message)
  expect(others).toEqual([])
  return ['takenOver', 'forAll', 'rulesOff', 'kept'].filter(key => only.includes(model[key]))
}

describe('what the previous page kept in the browser', () => {
  const RULES = [
    { id: 1, from: 'MULTI', to: '', type: 'replace', flags: '', enabled: true },
    { id: 2, from: '(\\d+)p', to: '[$1]', type: 'regex', flags: 'gi', enabled: false },
  ]
  const PROFILE = {
    id: 'a',
    name: 'Mine',
    config: { movie: '{t} {y}', tv: '{n} {sxe} {t} {subt}', lang: 'de-DE' },
  }

  function keepAll() {
    keep('mk_anomaly_rules', {
      maxDots: 5,
      _tmdbLang: 'it-IT',
      _renameFormat: { movie: '{t} [{y}]', tv: '{n} - {s00e00} - {airdate}' },
    })
    keep('mk_custom_rules', RULES)
    keep('mk_rename_profiles', [PROFILE])
  }

  it('counts for every administrator from then on, and leaves the browser', async () => {
    keepAll()

    expect(await load()).toEqual({
      language: 'it-IT',
      digits: 2,
      series: '{title} - S{season}E{episode} - {date}',
      movie: '{title} [{year}]',
      rules: [
        { find: 'MULTI', replace: '', is_expression: false, is_on: true },
        { find: '(\\d+)p', replace: '[\\1]', is_expression: true, is_on: false },
      ],
      saved: [
        {
          name: 'Mine',
          series: '{title} {season}x{episode} {name} {audio}',
          movie: '{title} {year}',
          language: 'de-DE',
        },
      ],
    })
    expect(message()).toEqual(['takenOver', 'forAll', 'kept'])
    expect(localStorage.getItem('mk_custom_rules')).toBeNull()
    expect(localStorage.getItem('mk_rename_profiles')).toBeNull()
    expect(JSON.parse(localStorage.getItem('mk_anomaly_rules'))).toEqual({ maxDots: 5 })
    await load()
    expect(sent).toHaveLength(1)
  })

  it('never takes the place of what an administrator chose for all, and loses nothing', async () => {
    keepAll()
    const rules = [{ find: 'a', replace: 'b', is_expression: false, is_on: true }]
    shared = { ...NAMING, language: 'en-US', movie: '{year} {title}', rules }

    const naming = await load()

    expect(naming).toMatchObject({
      language: 'en-US',
      movie: '{year} {title}',
      series: NAMING.series,
    })
    expect(naming.rules.map(one => [one.find, one.is_on])).toEqual([
      ['a', true],
      ['MULTI', false],
      ['(\\d+)p', false],
    ])
    const { fromBrowser } = fr.fileManager.model
    expect(naming.saved).toMatchObject([
      { name: 'Mine' },
      {
        name: fromBrowser,
        language: 'it-IT',
        movie: '{title} [{year}]',
        series: '{title} - S{season}E{episode} - {date}',
      },
    ])
    expect(message()).toEqual(['takenOver', 'rulesOff', 'kept'])
    await load()
    expect(sent).toHaveLength(1)
  })

  it('keeps what a third browser had, under a name of its own', async () => {
    keepAll()
    const { fromBrowser } = fr.fileManager.model
    const saved = [
      { name: 'Mine', series: '{title} {episode}', movie: '{title}', language: '' },
      { name: fromBrowser, series: '{title} {episode}', movie: '{title}', language: 'pl-PL' },
    ]
    const rules = [{ find: 'MULTI', replace: 'VF', is_expression: false, is_on: true }]
    shared = { ...NAMING, language: 'en-US', movie: '{year} {title}', saved, rules }

    const naming = await load()

    expect(naming.saved.map(one => [one.name, one.language])).toEqual([
      ['Mine', ''],
      [fromBrowser, 'pl-PL'],
      ['Mine (2)', 'de-DE'],
      [`${fromBrowser} (2)`, 'it-IT'],
    ])
    // The same words replaced by others: both are there, and only the one of all is on.
    expect(naming.rules.map(one => [one.find, one.replace, one.is_on])).toEqual([
      ['MULTI', 'VF', true],
      ['MULTI', '', false],
      ['(\\d+)p', '[\\1]', false],
    ])
    expect(message()).toEqual(['takenOver', 'rulesOff', 'kept'])
  })

  it('changes no name of anybody once another browser gave something, were it a single rule', async () => {
    keepAll()
    shared = {
      ...NAMING,
      rules: [{ find: 'a', replace: '', is_expression: false, is_on: false }],
    }
    const naming = await load()
    expect(naming).toMatchObject({
      language: '',
      series: NAMING.series,
      movie: NAMING.movie,
    })
    expect(naming.rules.some(one => one.is_on)).toBe(false)
    expect(naming.saved).toHaveLength(2)
  })

  it('gives what it still had when the page lost some of it', async () => {
    keep('mk_rename_profiles', [null, PROFILE])
    expect((await load()).saved.map(one => one.name)).toEqual(['Mine'])
  })

  it('does not write again in the browser what was given, when the checks are saved', async () => {
    keepAll()
    const checks = JSON.parse(localStorage.getItem('mk_anomaly_rules'))
    // Not given yet, as the server is away: still there.
    saveAnomalyRules({ ...checks, maxDots: 6 })
    expect((await load()).language).toBe('it-IT')
    saveAnomalyRules({ ...checks, maxDots: 7 })
    expect(JSON.parse(localStorage.getItem('mk_anomaly_rules'))).toEqual({ maxDots: 7 })
  })

  it('leaves out the expressions the server refuses, and those alone', async () => {
    keepAll()
    keep('mk_custom_rules', [...RULES, { from: '(a+)+', to: '', type: 'regex', enabled: true }])
    refusals = ['naming_rule_not_safe', null, null, 'naming_rule_not_safe']

    expect((await load()).rules.map(rule => rule.find)).toEqual(['MULTI', '(\\d+)p'])
    expect(toasts.value[0].message).toContain("n'a pas pu être reprise : (a+)+.")
  })

  it('stays there when the server cannot take it, for the next visit', async () => {
    keepAll()
    refusals = ['naming_changed']
    expect(await load()).toEqual(NAMING)
    expect(toasts.value).toEqual([])

    expect((await load()).language).toBe('it-IT')
  })

  it.each([
    ['nothing', {}],
    ['the usual models', { _renameFormat: { movie: '{t} ({y})', tv: '{n} - {s00e00} - {t}' } }],
    [
      'models that would give one name to several files',
      { _renameFormat: { movie: '{y}', tv: '{n}' } },
    ],
    ['a language that is no longer there', { _tmdbLang: 'xx-XX' }],
  ])('asks nothing of the server with %s', async (_what, checks) => {
    keep('mk_anomaly_rules', checks)
    keep('mk_custom_rules', [{ from: '' }, null, { from: 'a'.repeat(121) }])

    expect(await load()).toEqual(NAMING)
    expect(sent).toEqual([])
  })

  it('does not keep the page from its settings when it cannot be read', async () => {
    localStorage.setItem('mk_custom_rules', '{"a": 1}')
    localStorage.setItem('mk_rename_profiles', 'not json')

    expect(await load()).toEqual(NAMING)
  })
})
