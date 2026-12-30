/** The titles left aside: how many there are, and that the list opens. */
import { expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import i18n from '@/i18n'
import StatsRecreatedCard from '@/components/stats/StatsRecreatedCard.vue'

const apiPost = vi.fn()
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiPost }),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => vi.fn() }))

const named = n =>
  Array.from({ length: n }, (_, i) => ({
    item_id: `old-${i}`,
    title: `Test Movie ${i}`,
    reason: 'movie_not_found',
  }))

it.each([
  [71, 50, '71 titres laissés de côté', 'et 21 autres'],
  [2, 2, '2 titres laissés de côté', null],
])('says %i left aside when %i are named', async (skipped, listed, count, more) => {
  i18n.global.locale.value = 'fr'
  apiPost.mockResolvedValueOnce({ paired: 0, skipped, skipped_titles: named(listed) })
  const wrapper = mount(StatsRecreatedCard, {
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await wrapper.get('button').trigger('click')
  await flushPromises()

  expect(wrapper.get('summary').text()).toBe(count)
  expect(wrapper.find('summary .rc-chevron').exists()).toBe(true)
  const rows = wrapper.findAll('.rc-skipped .rc-row').map(row => row.text())
  expect(rows).toHaveLength(listed + (more ? 1 : 0))
  if (more) expect(rows.at(-1)).toBe(more)
})
