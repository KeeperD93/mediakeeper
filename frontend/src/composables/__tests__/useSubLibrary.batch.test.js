/** A batch of subtitles tells the server which files it is for: at another path than the media server's, their size does. */
import { expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const apiGet = vi.fn()
const apiPost = vi.fn()
vi.mock('@/composables/useApi', async original => ({
  ...(await original()),
  useApi: () => ({ apiGet, apiPost }),
}))

import i18n from '@/i18n'
import { useSubLibrary } from '@/composables/useSubLibrary'

const film = { item_id: '1', name: 'Test Movie', type: 'Movie', subtitle_status: { fre: false } }

it('a batch sends the path and the size of each file', async () => {
  const listed = { ...film, file_path: 'D:\\films\\Test Movie.mkv', file_size: 12345 }
  apiGet.mockResolvedValue({ items: [listed], total: 1 })
  let library
  const page = mount(
    { setup: () => ((library = useSubLibrary()), () => null) },
    { global: { plugins: [i18n] } },
  )
  await flushPromises()

  library.toggleItemSelect(library.displayItems.value[0])
  await library.startBatch()

  const [address, body] = apiPost.mock.calls.at(-1)
  expect(address).toBe('/api/subtitles/batch-download')
  expect(body.items).toEqual([
    expect.objectContaining({ emby_item_id: '1', file_path: listed.file_path, file_size: 12345 }),
  ])
  page.unmount()
})
