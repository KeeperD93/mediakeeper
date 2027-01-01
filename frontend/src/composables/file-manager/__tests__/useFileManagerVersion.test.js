/** Which media manager opens: the last one of this browser at once, then the choice of the account. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FILE_MANAGER_VERSION } from '@/constants/fileManager'

const { NEW, CLASSIC } = FILE_MANAGER_VERSION
const api = vi.hoisted(() => ({ apiGet: vi.fn(), apiPost: vi.fn(), showToast: vi.fn() }))
vi.mock('@/composables/useApi', () => ({ useApi: () => api }))
vi.mock('@/composables/useToast', () => ({ useToast: () => api }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))

/** The page as a browser opens it, with what it kept. */
async function open(kept) {
  if (kept) localStorage.setItem('mk_file_manager', kept)
  vi.resetModules()
  const { useFileManagerVersion } = await import('../useFileManagerVersion')
  return useFileManagerVersion()
}

beforeEach(() => {
  localStorage.clear()
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => vi.resetAllMocks())

describe('useFileManagerVersion', () => {
  it('opens the previous version until the new one is chosen', async () => {
    api.apiGet.mockResolvedValue({ theme: 'dark' })
    const { version, loadVersion } = await open()
    await loadVersion()
    expect(version.value).toBe(CLASSIC)
  })

  it('follows the choice made on another browser', async () => {
    api.apiGet.mockResolvedValue({ file_manager: NEW })
    const { version, loadVersion } = await open()
    await loadVersion()
    expect(version.value).toBe(NEW)
    expect((await open()).version.value).toBe(NEW)
  })

  it('opens the one chosen at once, and a late answer does not take it back', async () => {
    let answer
    api.apiGet.mockReturnValue(new Promise(resolve => (answer = resolve)))
    const { version, loadVersion, openVersion } = await open()
    const loaded = loadVersion()
    await openVersion(NEW)
    answer({ file_manager: CLASSIC })
    await loaded
    expect(version.value).toBe(NEW)
    expect(api.apiPost).toHaveBeenCalledWith('/api/auth/preferences', { file_manager: NEW })
  })

  it('says when the account could not keep the choice, and opens it all the same', async () => {
    api.apiPost.mockRejectedValue(new Error('down'))
    const { version, openVersion } = await open()
    await openVersion(NEW)
    expect(version.value).toBe(NEW)
    expect(api.showToast).toHaveBeenCalledOnce()
  })

  it('ignores what it does not know', async () => {
    api.apiGet.mockResolvedValue({ file_manager: 'later' })
    const { version, loadVersion } = await open('other')
    await loadVersion()
    expect(version.value).toBe(CLASSIC)
  })
})
