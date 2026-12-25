/** A series made again on the media server: the poster of its former id is gone until the next daily scan. */
import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key, locale: { value: 'en' } }),
}))

import WlSeriesCard from '@/components/watchlist/WlSeriesCard.vue'

function posterOf(posters) {
  const card = mount(WlSeriesCard, {
    props: {
      series: { tmdb_id: 1, name: 'Test Series', seasons: [], ...posters },
      ignoredSet: new Set(),
    },
    global: { mocks: { $t: key => key } },
  })
  return () => card.find('.wlsc-poster img')
}

describe('WlSeriesCard — poster', () => {
  it('falls back to the one of TMDB, then to the icon', async () => {
    const poster = posterOf({
      emby_poster: '/api/emby/image/former',
      poster: 'https://tmdb.test/p.jpg',
    })
    expect(poster().attributes('src')).toBe('/api/emby/image/former')

    await poster().trigger('error')
    expect(poster().attributes('src')).toBe('https://tmdb.test/p.jpg')

    await poster().trigger('error')
    expect(poster().exists()).toBe(false)
  })
})
