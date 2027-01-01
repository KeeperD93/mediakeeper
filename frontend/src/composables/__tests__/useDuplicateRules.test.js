// The rules of the Duplicates page choose files to delete: saved as they change, never over newer ones.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick } from 'vue'
import { flushPromises } from '@vue/test-utils'

const apiGet = vi.fn()
const apiPut = vi.fn()
const showToast = vi.fn()
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet, apiPut }),
  resolveScopedError: (_scope, code, fallback) => (code === 'rules_changed' ? code : fallback),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))

import { useDuplicateRules } from '@/composables/useDuplicateRules'

const FORMER_KEY = 'mk_doublon_rules'
const LARGEST = { field: 'keep_largest', value: '' }
const HEVC = { field: 'codec', value: 'HEVC' }

// What a request and its answer make of an object: a copy, in JSON.
const answered = value => JSON.parse(JSON.stringify(value))

let server
const open = async () => {
  const page = effectScope().run(useDuplicateRules)
  await page.loadRules()
  await flushPromises()
  return page
}

beforeEach(() => {
  server = null
  vi.spyOn(console, 'error').mockImplementation(() => {})
  showToast.mockReset()
  apiGet.mockReset().mockImplementation(async () => ({ rules: answered(server) }))
  apiPut.mockReset().mockImplementation(async (_url, { rules, replaces }) => {
    if (JSON.stringify(replaces) !== JSON.stringify(server)) throw new Error('rules_changed')
    server = answered(rules)
    return { rules: answered(rules) }
  })
  localStorage.clear()
})

describe('useDuplicateRules', () => {
  it('saves a rule as soon as it is added, changed or removed', async () => {
    const { rules } = await open()
    expect(apiPut).not.toHaveBeenCalled()

    rules.value.push({ ...LARGEST })
    await flushPromises()
    rules.value[0].field = 'codec'
    rules.value[0].value = 'HEVC'
    await flushPromises()
    expect(server).toEqual([HEVC])

    // Another visit finds the rule as it was left.
    expect((await open()).rules.value).toEqual([HEVC])

    rules.value.splice(0, 1)
    await flushPromises()
    expect(server).toEqual([])
  })

  it('saves a change made to the rules the server already held', async () => {
    server = [LARGEST]
    const { rules } = await open()

    rules.value.push({ ...HEVC })
    await flushPromises()
    rules.value[0].field = 'keep_smallest'
    await flushPromises()

    expect(server).toEqual([{ field: 'keep_smallest', value: '' }, HEVC])
  })

  it.each([
    ['other rules', [HEVC], 1],
    ['the same rules', [{ field: 'keep_largest' }], 0],
    ['no rule', [], 0],
    ['something else', { field: 'codec' }, 0],
  ])(
    'says once that the rules of all replace those of this browser: %s',
    async (_, former, times) => {
      server = [LARGEST]
      localStorage.setItem(FORMER_KEY, JSON.stringify(former))

      await open()
      const { rules } = await open()

      expect(rules.value).toEqual([LARGEST])
      expect(showToast.mock.calls.map(([message]) => message)).toEqual(
        Array(times).fill('duplicates.rulesReplaced'),
      )
    },
  )

  it('brings over the rules this browser held, once', async () => {
    localStorage.setItem(FORMER_KEY, JSON.stringify([HEVC, { field: 'keep_largest' }]))

    await open()

    expect(server).toEqual([HEVC, LARGEST])
    expect(localStorage.getItem(FORMER_KEY)).toBeNull()
  })

  it('never brings them over those of the server, even when it holds none', async () => {
    server = []
    localStorage.setItem(FORMER_KEY, JSON.stringify([HEVC]))

    const { rules } = await open()

    expect(rules.value).toEqual([])
    expect(apiPut).not.toHaveBeenCalled()
    expect(localStorage.getItem(FORMER_KEY)).toBeNull()
  })

  it('shows the rules of another administrator instead of writing over them', async () => {
    const { rules } = await open()
    server = [LARGEST]

    rules.value.push({ ...HEVC })
    await flushPromises()

    expect(server).toEqual([LARGEST])
    expect(rules.value).toEqual([LARGEST])
    expect(showToast).toHaveBeenCalledWith('rules_changed', expect.anything())
  })

  it('says when a rule was not saved, and saves it with the next change', async () => {
    const { rules } = await open()
    apiPut.mockRejectedValueOnce(new TypeError('Failed to fetch'))

    rules.value.push({ ...LARGEST })
    await flushPromises()
    expect(showToast).toHaveBeenCalledWith('duplicates.rulesNotSaved', expect.anything())
    expect(rules.value).toEqual([LARGEST])

    rules.value.push({ ...HEVC })
    await flushPromises()
    expect(server).toEqual([LARGEST, HEVC])
  })

  it('sends quick changes in their order', async () => {
    const { rules } = await open()
    for (const value of ['H264', 'AV1', 'HEVC']) {
      rules.value = [{ field: 'codec', value }]
      await nextTick()
    }
    await flushPromises()

    expect(server).toEqual([HEVC])
    expect(showToast).not.toHaveBeenCalled()
  })

  it('writes nothing over rules it could not read', async () => {
    apiGet.mockRejectedValue(new TypeError('Failed to fetch'))

    const { rules, rulesRead } = await open()

    expect(rulesRead.value).toBe(false)
    expect(rules.value).toEqual([])
    expect(apiPut).not.toHaveBeenCalled()
  })
})
