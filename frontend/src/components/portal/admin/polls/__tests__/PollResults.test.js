/** The results as the administration reads them: bars, then names or texts on demand. */
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { aPoll, mountInFrench } from '@/__tests__/pollFixtures'

const apiGet = vi.fn()
const confirm = vi.fn()
const showToast = vi.fn()
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => confirm }))

import PollResults from '../PollResults.vue'

let wrapper
const removeText = vi.fn()
const shown = poll => {
  wrapper = mountInFrench(PollResults, { props: { poll, removeText } })
}
beforeEach(() => vi.resetAllMocks())
afterEach(() => wrapper.unmount())
const said = () => wrapper.findAll('.apa-row').map(row => row.text())
const button = name => wrapper.findAll('button').find(b => b.text().includes(name))

it('unfolds one answer at a time, with the names of those who chose it', async () => {
  shown(aPoll())
  expect(wrapper.text()).toContain('2 votes')
  expect(wrapper.text()).toContain('67 %')
  apiGet.mockResolvedValue({ total: 2, items: [{ name: 'Alice' }, { name: null }] })
  await button('Comedy').trigger('click')
  await flushPromises()
  expect(apiGet).toHaveBeenCalledExactlyOnceWith('/api/portal/polls/7/answers?pick=0&page=1')
  expect(said()).toEqual(['Alice', 'Compte supprimé'])
  expect(button('Comedy').attributes('aria-expanded')).toBe('true')

  await button('Drama').trigger('click')
  await flushPromises()
  expect(button('Comedy').attributes('aria-expanded')).toBe('false')
  expect(wrapper.findAll('.apa')).toHaveLength(1)
})

it('names nobody in an anonymous poll: only what was written unfolds', async () => {
  shown(
    aPoll({ anonymous: true, shows_names: false, free_text: true, votes: [2, 1, 1], voters: 4 }),
  )
  expect(wrapper.findAll('button').map(b => b.text())).toHaveLength(1)
  apiGet.mockResolvedValue({ total: 1, items: [{ text: 'A western' }] })
  await button('Autre').trigger('click')
  await flushPromises()
  expect(said()).toEqual(['A western'])
  expect(wrapper.text()).toContain('administrateurs compris')
})

it('follows the votes without closing what is unfolded, but leaves a longer list where it is', async () => {
  const page = n => ({
    total: 45,
    items: Array.from({ length: 20 }, (_, i) => ({ name: `M${n}-${i}` })),
  })
  shown(aPoll())
  apiGet.mockResolvedValue(page(1))
  await button('Comedy').trigger('click')
  await flushPromises()
  await wrapper.setProps({ poll: aPoll({ votes: [3, 1], voters: 4 }) })
  await flushPromises()
  expect(apiGet).toHaveBeenCalledTimes(2)

  apiGet.mockResolvedValue(page(2))
  await button('Charger plus').trigger('click')
  await flushPromises()
  expect(said()).toHaveLength(40)
  await wrapper.setProps({ poll: aPoll({ votes: [4, 1], voters: 5 }) })
  await flushPromises()
  expect(said()).toHaveLength(40)
  expect(apiGet).toHaveBeenCalledTimes(3)
})

it('takes a text out once confirmed, shown as it is about to go', async () => {
  apiGet.mockResolvedValue({
    total: 2,
    items: [
      { name: 'Bob', text: 'Rude' },
      { name: 'Alice', text: 'Kind' },
    ],
  })
  shown(aPoll({ options: [], free_text: true, votes: [2], voters: 2, leading: [] }))
  await flushPromises()
  apiGet.mockResolvedValue({ total: 1, items: [{ name: 'Alice', text: 'Kind' }] })
  const bin = () => wrapper.get('[aria-label="Supprimer cette réponse"]')

  confirm.mockResolvedValueOnce(false)
  await bin().trigger('click')
  await flushPromises()
  expect(removeText).not.toHaveBeenCalled()

  confirm.mockResolvedValueOnce(true)
  removeText.mockResolvedValue({ success: true })
  await bin().trigger('click')
  await flushPromises()
  expect(confirm.mock.lastCall[0].items).toEqual(['Rude'])
  expect(removeText).toHaveBeenCalledExactlyOnceWith(7, 'Rude')
  expect(said()).toEqual(['AliceKind'])
  expect(wrapper.emitted('changed')).toHaveLength(1)
  expect(document.activeElement).toBe(wrapper.get('.apa-list').element)
})

it('says that the names could not be read, and tries again', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  shown(aPoll())
  apiGet.mockRejectedValueOnce(new Error('http_500'))
  await button('Comedy').trigger('click')
  await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toContain('Échec du chargement')
  apiGet.mockResolvedValue({ total: 1, items: [{ name: 'Alice' }] })
  await button('Réessayer').trigger('click')
  await flushPromises()
  expect(said()).toEqual(['Alice'])
})
