import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({ fetchApiResponse: vi.fn() }))
vi.mock('@/composables/apiClient', () => ({ fetchApiResponse: mocks.fetchApiResponse }))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({}) }))

import { useGdprUser } from '@/composables/portal/useGdprUser'

function answerNamed(disposition) {
  const headers = new Headers(disposition ? { 'content-disposition': disposition } : {})
  mocks.fetchApiResponse.mockResolvedValueOnce({
    ok: true,
    status: 200,
    headers,
    blob: async () => new Blob(['zip']),
  })
}

describe('the archive of a member', () => {
  let savedAs

  beforeEach(() => {
    vi.useFakeTimers()
    savedAs = null
    vi.stubGlobal('URL', { createObjectURL: () => 'blob:archive', revokeObjectURL: () => {} })
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () {
      savedAs = this.download
    })
  })

  afterEach(() => {
    vi.runAllTimers()
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it.each([
    [
      'a name in another alphabet',
      `attachment; filename="export--1.zip"; filename*=UTF-8''export-%D0%94%D0%B8-1.zip`,
      'export-Ди-1.zip',
    ],
    ['a plain name', 'attachment; filename="export-alice-1.zip"', 'export-alice-1.zip'],
    ['no name at all', null, 'mediakeeper-export.zip'],
  ])('is saved under %s', async (_case, disposition, expected) => {
    answerNamed(disposition)

    await useGdprUser().exportMyData()

    expect(savedAs).toBe(expected)
  })
})
