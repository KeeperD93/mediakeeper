/** A figure still to come is a grey card; one the server did not give keeps its name, over a dash. */
import { expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'

import StatCard from '@/components/dashboard/widgets/StatCard.vue'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.stubGlobal('matchMedia', () => ({
  matches: true,
  addEventListener() {},
  removeEventListener() {},
}))

const card = value => mount(StatCard, { props: { label: 'Duplicates', value } })

it('waits without a word, then says it has no figure', async () => {
  const waiting = card(null)
  expect(waiting.text()).toBe('')
  expect(waiting.find('.wg-skel-val').exists()).toBe(true)

  await waiting.setProps({ value: '—' })
  await nextTick()
  expect(waiting.text()).toBe('Duplicates—')
  expect(waiting.find('.wg-skel-val').exists()).toBe(false)
})

it.each([
  ['0', '0'],
  [0, '0'],
  ['12', '12'],
])('shows %j as soon as it opens', async (value, shown) => {
  const opened = card(value)
  await nextTick()
  expect(opened.find('.wg-stat-val').text()).toBe(shown)
})
