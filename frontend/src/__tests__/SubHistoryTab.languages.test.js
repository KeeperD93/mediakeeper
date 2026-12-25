/** The history of the subtitles filters by the languages it holds, whatever they are. */
import { describe, it, expect, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const apiGet = vi.fn()
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet }) }))

import i18n from '@/i18n'
import SubHistoryTab from '@/components/subtitles/SubHistoryTab.vue'

describe('SubHistoryTab — languages', () => {
  it('offers those of the history, and asks for the one chosen', async () => {
    apiGet.mockResolvedValue({ items: [], total: 0, languages: ['el', 'nl'] })
    const tab = mount(SubHistoryTab, { global: { plugins: [i18n], mocks: { $t: key => key } } })
    await flushPromises()

    const filter = tab.find('select')
    expect(filter.findAll('option').map(option => option.text())).toEqual([
      'subtitles.typeAll',
      'EL',
      'NL',
    ])

    await filter.setValue('nl')
    expect(apiGet.mock.lastCall[0]).toContain('language=nl')
  })
})
