/**
 * Running the polls: what is written survives a refusal, what is asked twice is asked first,
 * and the history unrolled stays under what the server says again.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { aPoll, mountInFrench } from '@/__tests__/pollFixtures'

const api = { apiGet: vi.fn(), apiPost: vi.fn(), apiPut: vi.fn(), apiDelete: vi.fn() }
const showToast = vi.fn()
const confirm = vi.fn()
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => api,
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => confirm }))

import AdminPolls from '../../AdminPolls.vue'

const managed = (id, changes) =>
  aPoll({ id, audience: 'everyone', result_days: 7, can_be_corrected: true, ...changes })
const over = (id, changes) => managed(id, { open: false, can_be_corrected: false, ...changes })
const page = changes => ({
  open: [],
  items: [],
  next_cursor: null,
  audiences: { everyone: 12, staff: 3, admins: 1, moderators: 2 },
  ...changes,
})

let wrapper
async function shown(answer) {
  api.apiGet.mockResolvedValue(page(answer))
  wrapper = mountInFrench(AdminPolls)
  await flushPromises()
}
const button = name => wrapper.findAll('button').find(b => b.text().trim() === name)
const field = name =>
  wrapper.findAll('label').find(label => label.text().startsWith(name)).element.control
const questions = () => wrapper.findAll('.apr-question').map(q => q.text())

beforeEach(() => {
  vi.resetAllMocks()
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => wrapper.unmount())

async function write(question = 'Which movie?') {
  await button('Créer un sondage').trigger('click')
  await wrapper.find('textarea').setValue(question)
  const options = wrapper.findAll('.apo-input')
  await options[0].setValue('Comedy')
  await options[1].setValue('Drama')
}

describe('creating one', () => {
  it('sends what was written, closes, and says that the members are told', async () => {
    await shown()
    await write()
    api.apiPost.mockResolvedValue({ id: 1 })
    await button('Lancer le sondage').trigger('click')
    await flushPromises()

    expect(api.apiPost).toHaveBeenCalledExactlyOnceWith(
      '/api/portal/polls',
      expect.objectContaining({ question: 'Which movie?', options: ['Comedy', 'Drama'] }),
    )
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(showToast.mock.calls[0][0]).toContain('les membres sont prévenus')
  })

  it('loses nothing when the server refuses it, and says why', async () => {
    await shown()
    await write()
    api.apiPost.mockRejectedValue(new Error('poll_already_open'))
    await button('Lancer le sondage').trigger('click')
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toBe(
      'La même question est déjà ouverte aux mêmes personnes.',
    )
    expect(wrapper.find('textarea').element.value).toBe('Which movie?')
    expect(wrapper.findAll('.apo-input').map(input => input.element.value)).toEqual([
      'Comedy',
      'Drama',
    ])
    expect(showToast).not.toHaveBeenCalled()
  })

  it('loses nothing when nothing answered either', async () => {
    await shown()
    await write()
    api.apiPost.mockRejectedValue(new Error('http_502'))
    await button('Lancer le sondage').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).not.toBe('')
    expect(wrapper.find('textarea').element.value).toBe('Which movie?')
  })

  it('asks before what was written is thrown away, and only then', async () => {
    await shown()
    await button('Créer un sondage').trigger('click')
    await button('Annuler').trigger('click')
    expect(confirm).not.toHaveBeenCalled()

    await write()
    confirm.mockResolvedValueOnce(false)
    await button('Annuler').trigger('click')
    await flushPromises()
    expect(wrapper.find('textarea').element.value).toBe('Which movie?')

    confirm.mockResolvedValueOnce(true)
    await wrapper.get('.pt-popup-overlay').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
  })

  it('waits for one to close once three are open', async () => {
    await shown({ open: [managed(3), managed(2), managed(1)] })
    expect(button('Créer un sondage').element.disabled).toBe(true)
    expect(wrapper.text()).toContain('3 sondages sont ouverts')
  })
})

describe('correcting one', () => {
  it('sends the words and the revision that was read', async () => {
    await shown({ open: [managed(4, { revision: 3 })] })
    await button('Corriger').trigger('click')
    expect(field('Question').value).toBe('Which movie?')
    expect(wrapper.text()).toContain('ne changent plus')
    await wrapper.find('textarea').setValue('Which show?')
    api.apiPut.mockResolvedValue({ revision: 4 })
    await button('Enregistrer').trigger('click')
    await flushPromises()
    expect(api.apiPut).toHaveBeenCalledExactlyOnceWith('/api/portal/polls/4', {
      question: 'Which show?',
      description: null,
      options: ['Comedy', 'Drama'],
      free_text: false,
      multiple: false,
      revision: 3,
    })
  })

  it('is over once somebody answered, and the row says so', async () => {
    await shown({ open: [managed(4, { can_be_corrected: false })] })
    expect(button('Corriger').element.disabled).toBe(true)
    expect(wrapper.text()).toContain('ce sondage ne se corrige plus')
  })
})

describe('closing and deleting one', () => {
  it('asks first, and does nothing on a no', async () => {
    await shown({ open: [managed(4)] })
    confirm.mockResolvedValue(false)
    await button('Clore').trigger('click')
    await button('Supprimer').trigger('click')
    await flushPromises()
    expect(confirm.mock.calls.map(([asked]) => asked.title)).toEqual([
      'Clore ce sondage ?',
      'Supprimer ce sondage ?',
    ])
    expect(api.apiPost).not.toHaveBeenCalled()
    expect(api.apiDelete).not.toHaveBeenCalled()
  })

  it('moves it to the history once closed, and keeps the focus on the page', async () => {
    await shown({ open: [managed(4)] })
    confirm.mockResolvedValue(true)
    api.apiPost.mockResolvedValue({ success: true })
    api.apiGet.mockResolvedValue(page({ items: [over(4)] }))
    button('Clore').element.focus()
    await button('Clore').trigger('click')
    await flushPromises()
    expect(api.apiPost).toHaveBeenCalledExactlyOnceWith('/api/portal/polls/4/close')
    expect(button('Clore')).toBeUndefined()
    expect(wrapper.text()).toContain('Historique')
    expect(document.activeElement.textContent).toBe('Sondages ouverts')
  })

  it('says what the server refused', async () => {
    await shown({ open: [managed(4)] })
    confirm.mockResolvedValue(true)
    api.apiDelete.mockRejectedValue(new Error('poll_not_found'))
    await button('Supprimer').trigger('click')
    await flushPromises()
    expect(showToast).toHaveBeenCalledExactlyOnceWith("Ce sondage n'existe plus.", 'err')
  })
})

describe('the history', () => {
  it('unrolls a page at a time, and what is read again leaves it unrolled', async () => {
    vi.useFakeTimers()
    try {
      await shown({
        items: [over(9, { question: 'Nine?' }), over(8, { question: 'Eight?' })],
        next_cursor: 'c',
      })
      api.apiGet.mockResolvedValue(page({ items: [over(7, { question: 'Seven?' })] }))
      await button('Charger plus').trigger('click')
      await flushPromises()
      expect(api.apiGet.mock.lastCall[0]).toBe('/api/portal/polls/admin?limit=20&cursor=c')
      expect(questions()).toEqual(['Nine?', 'Eight?', 'Seven?'])

      api.apiGet.mockResolvedValue(
        page({
          items: [over(10, { question: 'Ten?' }), over(9, { question: 'Nine?' })],
          next_cursor: 'c',
        }),
      )
      await vi.advanceTimersByTimeAsync(30_000)
      expect(questions()).toEqual(['Ten?', 'Nine?', 'Eight?', 'Seven?'])
      expect(button('Charger plus')).toBeUndefined() // the end was reached already
    } finally {
      vi.useRealTimers()
    }
  })

  it('says that it could not be read, and tries again', async () => {
    api.apiGet.mockRejectedValue(new Error('http_500'))
    wrapper = mountInFrench(AdminPolls)
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Échec du chargement')
    api.apiGet.mockResolvedValue(page({ open: [managed(1)] }))
    await button('Réessayer').trigger('click')
    await flushPromises()
    expect(questions()).toEqual(['Which movie?'])
  })
})
