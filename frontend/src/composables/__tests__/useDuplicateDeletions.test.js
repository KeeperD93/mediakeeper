// What the Duplicates page tells before a file goes, and what it asks the server.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

const apiPost = vi.fn()
const mkConfirm = vi.fn()
vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiPost }),
  resolveApiError: code => code,
  resolveScopedError: (_, code) => code,
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => mkConfirm }))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key, named) => (named?.languages ? `${key}(${named.languages})` : key),
    locale: { value: 'en' },
  }),
}))
// Avoid pulling the real i18n singleton (via bytes and datetime) into this unit test.
vi.mock('@/utils/bytes', () => ({ formatBytes: String }))
vi.mock('@/utils/datetime', () => ({ localizedDate: () => '' }))

import { useDuplicateDeletions } from '@/composables/useDuplicateDeletions'

const file = (name, height, audio, more = {}) => ({
  path: `/media/${name}/Test Movie.mkv`,
  name: 'Test Movie.mkv',
  height,
  size_bytes: height * 1e6,
  version: 0,
  audio,
  ...more,
})
const sharp = file('4K', 2160, ['eng'])
const dubbed = file('HD', 1080, ['eng', 'fre'])
const plain = file('SD', 480, ['eng'])

function page(sources, rules = [{ field: 'keep_largest' }]) {
  const item = { id: 'm1', title: 'Test Movie', sources }
  const duplicates = ref([item])
  const deletions = useDuplicateDeletions({
    duplicates,
    activeDuplicates: duplicates,
    ignoredRead: ref(true),
    rules: ref(rules),
    readDuplicates: vi.fn(),
    loadHistory: vi.fn(),
    loadHistoryStats: vi.fn(),
    // Off: what the questions say of a file gone for good.
    trash: { loadTrashSettings: async () => ({ on: false, days: 30 }), loadTrash: vi.fn() },
  })
  return { item, duplicates, ...deletions }
}
const asked = () => apiPost.mock.calls.find(([url]) => url === '/api/duplicates/delete')[1].copies
const told = () => mkConfirm.mock.calls[0][0].message

beforeEach(() => {
  apiPost.mockReset()
  apiPost.mockImplementation(async (_url, body) => ({
    results: (body.copies ?? []).map(() => ({ success: true })),
  }))
  mkConfirm.mockReset()
  mkConfirm.mockResolvedValue(true)
})

describe('the languages of the copies', () => {
  it('a rule leaves the only copy to speak one, and sends what each speaks', async () => {
    const { applyRules, rulesMatchCount, duplicates } = page([sharp, dubbed, plain])
    expect(rulesMatchCount.value).toBe(1)

    await applyRules()

    expect(asked()).toHaveLength(1)
    expect(asked()[0]).toMatchObject({
      path: plain.path,
      audio: ['eng'],
      kept: [
        { path: sharp.path, audio: ['eng'] },
        { path: dubbed.path, audio: ['eng', 'fre'] },
      ],
      despite_languages: [],
      every_kept: true,
    })
    expect(duplicates.value[0].sources).toEqual([sharp, dubbed])
  })

  it.each([
    ['keepSource', sharp, true],
    ['keepSource', dubbed, false],
    ['deleteSource', dubbed, true],
    ['deleteSource', plain, false],
  ])('%s by hand says which go for good', async (gesture, src, loses) => {
    const { item, ...gestures } = page([sharp, dubbed])
    if (src === plain) item.sources = [sharp, plain]

    await gestures[gesture](item, src)

    expect(told().includes('duplicates.languagesLost(French)')).toBe(loses)
    expect(asked().map(copy => copy.despite_languages)).toEqual([loses ? ['fre'] : []])
    expect(asked().map(copy => copy.every_kept)).toEqual([false])
  })

  it('asks for ten files at a time: twenty of one date take forty seconds', async () => {
    const { item, keepSource } = page([
      sharp,
      ...Array.from({ length: 23 }, (_, n) => file(`Other ${n}`, 1080, ['eng'])),
    ])

    await keepSource(item, sharp)

    const requests = apiPost.mock.calls.filter(([url]) => url === '/api/duplicates/delete')
    expect(requests.map(([, { copies }]) => copies.length)).toEqual([10, 10, 3])
  })

  it('names a track without a language as unknown', async () => {
    const silent = file('Old', 480, ['und'])
    const { item, deleteSource } = page([sharp, silent])

    await deleteSource(item, silent)

    expect(told()).toContain('duplicates.languagesLost(duplicates.unknownLanguage)')
  })

  it('deletes nothing when the answer is no', async () => {
    mkConfirm.mockResolvedValue(false)
    const { item, keepSource } = page([sharp, dubbed])

    await keepSource(item, sharp)

    expect(apiPost).not.toHaveBeenCalled()
  })
})
