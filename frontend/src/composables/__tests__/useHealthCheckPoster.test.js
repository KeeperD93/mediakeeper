/** A click on a title of the Health page opens its own lines, whatever the image it bears. */
import { beforeEach, expect, it, vi } from 'vitest'

const apiGet = vi.fn()
vi.mock('@/composables/useApi', async original => ({
  ...(await original()),
  useApi: () => ({ apiGet }),
}))

import { useHealthCheckPoster } from '@/composables/useHealthCheckPoster'

beforeEach(() => {
  apiGet.mockReset().mockResolvedValue({ items: [{ id: 1, season_num: 2, episode_num: 3 }] })
})

it.each([
  ['a series', { key: 's:s1', item_id: 's1', is_series: true }, 'series/s1'],
  [
    'a series without an id, under the image of an episode',
    { key: 's:Test/Show ?', item_id: 'e1', is_series: true },
    'series/Test%2FShow%20%3F',
  ],
  ['a film', { key: 'm:f1', item_id: 'f1', is_series: false }, 'movie/f1'],
])('%s', async (_, item, address) => {
  const { detail, load } = useHealthCheckPoster()
  await load(item)
  expect(apiGet).toHaveBeenCalledWith(`/api/healthcheck/poster/${address}`)
  expect(detail.value.seasons?.map(season => season.num)).toEqual(item.is_series ? [2] : undefined)
})
