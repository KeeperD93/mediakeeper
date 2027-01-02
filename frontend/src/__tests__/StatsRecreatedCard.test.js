/** What would be relinked and what is left aside: one line for each title, and counts that tell of all. */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import i18n from '@/i18n'
import StatsRecreatedCard from '@/components/stats/StatsRecreatedCard.vue'

const apiPost = vi.fn()
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiPost }),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => vi.fn() }))

const line = (title, count, fields) => ({ title, count, kind: 'episode', ...fields })
const text = wrapper => wrapper.text().replace(/\s+/g, ' ')

async function look(answer) {
  apiPost.mockResolvedValueOnce({ paired: 0, skipped: 0, skipped_titles: [], ...answer })
  const wrapper = mount(StatsRecreatedCard, {
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  await wrapper.get('button').trigger('click')
  await flushPromises()
  return wrapper
}

const leftAside = wrapper => wrapper.findAll('.rc-skipped .rc-row').map(text)
const toRelink = wrapper => wrapper.findAll('.rc-list:not(.rc-skipped *) .rc-row').map(text)

beforeEach(() => {
  i18n.global.locale.value = 'fr'
})

describe('left aside', () => {
  it('is one line for a series, with how many episodes and the reason', async () => {
    const wrapper = await look({
      skipped: 15,
      skipped_titles: [
        line('Test Series', 13, { reason: 'series_not_found' }),
        line('Test Series', 1, { reason: 'episode_not_found' }),
        line('Test Movie', 1, { kind: 'movie', reason: 'several_movies' }),
      ],
    })

    expect(wrapper.get('summary').text()).toBe('15 épisodes et films laissés de côté')
    expect(wrapper.find('summary .rc-chevron').exists()).toBe(true)
    expect(leftAside(wrapper)).toEqual([
      'Test Series (13 épisodes) — aucune série de ce nom sur le serveur média',
      "Test Series (1 épisode) — absent de la série d'aujourd'hui, ou en double",
      "Test Movie (1 film) — plusieurs films portent ce nom, rien ne dit lequel c'était",
    ])
  })

  it('tells how many episodes and films the server did not name', async () => {
    const skipped_titles = Array.from({ length: 50 }, (_, n) =>
      line(`Test ${n}`, 3, { reason: 'series_not_found' }),
    )
    const wrapper = await look({ skipped: 171, skipped_titles })

    expect(wrapper.get('summary').text()).toBe('171 épisodes et films laissés de côté')
    expect(leftAside(wrapper)).toHaveLength(51)
    expect(leftAside(wrapper).at(-1)).toBe('et 21 autres épisodes et films')
  })

  it.each([
    [
      'fr',
      "les mêmes fichiers sont ailleurs dans vos bibliothèques, mais c'est peut-être une autre copie : l'historique n'y va pas tout de suite, au cas où l'original reviendrait",
    ],
    [
      'en',
      'the same files are elsewhere in your libraries, but it may be another copy: the history does not go there right away, in case the original comes back',
    ],
  ])('does not say how long the original is waited for, in %s', async (locale, said) => {
    i18n.global.locale.value = locale
    const wrapper = await look({
      skipped: 6,
      skipped_titles: [line('Test Series', 6, { reason: 'only_a_copy' })],
    })

    expect(leftAside(wrapper)[0]).toContain(said)
    expect(leftAside(wrapper)[0]).not.toMatch(/jours?|semaine|days?|week/)
  })
})

it.each([
  ['fr', 'si les épisodes vus suffisent à la reconnaître, il suit aussi les changements suivants'],
  ['en', 'if the episodes watched are enough to recognise it, it also follows later changes'],
])('says what it takes for the history to follow the next names, in %s', async (locale, said) => {
  i18n.global.locale.value = locale
  expect(text((await look({})).get('.tool-desc'))).toContain(said)
})

it.each([
  [
    'fr',
    "Une copie des mêmes fichiers, sous un autre nom, peut recevoir l'historique d'un titre absent : tout de suite si elle est dans la même bibliothèque ou vient d'arriver, bien plus tard sinon.",
  ],
  [
    'en',
    'A copy of the same files, under another name, can receive the history of a title that is gone: right away when it is in the same library or has just come, much later otherwise.',
  ],
])('says what a copy can receive, in %s', async (locale, said) => {
  i18n.global.locale.value = locale
  expect(text((await look({})).get('.tool-desc'))).toContain(said)
})

describe('to relink', () => {
  it('shows the name of today when it is another one', async () => {
    const wrapper = await look({
      paired: 9,
      details: [
        line('Test Series', 6, { to: "La Série d'essai" }),
        line('Test Story', 2, { to: 'Test Story' }),
      ],
    })

    expect(text(wrapper.get('[role=status]'))).toBe('9 épisodes et films à rattacher')
    expect(toRelink(wrapper)).toEqual([
      "Test Series → La Série d'essai (6 épisodes)",
      'Test Story (2 épisodes)',
      'et 1 autre épisode ou film',
    ])
  })
})
