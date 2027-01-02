/** The names of several folders at once: proposed, typed, and given only to those that are ticked. */
import { describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { FOLDER, gestures, open, useGestureBench } from './fileManagerGestures'
import { button, click, folder, line, listing, messages } from './fileManagerPage'

useGestureBench()
const NAMES = '/api/media/naming/folders'
const FOLDERS = ['Show.S01-S02-TEAM', 'Movie.2019', 'Kids']
const told = (i, name, state, why = null) => ({ path: `${FOLDER}/${FOLDERS[i]}`, name, state, why })

async function openWindow(answer) {
  await open(
    {},
    {
      '/api/media/folder/downloads': listing(
        FOLDERS.map(name => folder(`${FOLDER}/${name}`)),
        { here: FOLDER },
      ),
      [NAMES]: answer,
    },
  )
  for (const name of FOLDERS) await click(line(name).querySelector('.fm-box'))
  await click(button('Rename the folders…'))
}
const rows = () => [...document.querySelectorAll('.fm-fn-list li')]
const typed = row => row.querySelector('.fm-fn-name')
const isTicked = row => row.querySelector('[type="checkbox"]').checked

describe('new media manager — names of folders', () => {
  it('proposes them, ticks what is certain, and gives those that are ticked', async () => {
    let calls = 0
    await openWindow(() => {
      calls += 1
      const first = told(0, null, 'waiting')
      return [
        calls === 1 ? first : told(0, 'Show (2005)', 'sure'),
        told(1, 'Movie (2019)', 'check', 'title_unsure'),
        told(2, null, 'unknown', 'not_a_title'),
      ]
    })
    expect(calls).toBe(2)
    expect(rows().map(row => typed(row).value)).toEqual(['Show (2005)', 'Movie (2019)', 'Kids'])
    expect(rows().map(isTicked)).toEqual([true, false, false])
    expect(rows()[2].textContent).toContain('No film nor series')
    // A name that is typed is meant to be given.
    typed(rows()[2]).value = 'For kids'
    typed(rows()[2]).dispatchEvent(new Event('input'))
    await flushPromises()
    await click(button('Rename 2 folders'))
    expect(gestures().at(-1)[2]).toMatchObject({
      kind: 'rename',
      lines: [
        { path: `${FOLDER}/${FOLDERS[0]}`, name: 'Show (2005)' },
        { path: `${FOLDER}/Kids`, name: 'For kids' },
      ],
    })
  })

  it('asks for a whole library by parts, and fills each in its place', async () => {
    const many = Array.from({ length: 120 }, (_, i) => `Movie.${i}`)
    const asked = []
    await open(
      {},
      {
        '/api/media/folder/downloads': listing(
          many.map(name => folder(`${FOLDER}/${name}`)),
          { here: FOLDER },
        ),
        [NAMES]: (_, { paths }) => {
          asked.push(paths.length)
          // The last one is given the name of the first: no answer holds both.
          const nameOf = path => (path.endsWith('.119') ? '0' : path.split('.')[1])
          return paths.map(path => ({ path, name: nameOf(path), state: 'sure' }))
        },
      },
    )
    await click(button('Tick all'))
    await click(button('Rename the folders…'))
    expect(asked).toEqual([50, 50, 20])
    expect(rows().map(row => typed(row).value)).toEqual(many.map((_, i) => String(i % 119)))
    expect(
      rows()
        .filter(row => !isTicked(row))
        .map(row => rows().indexOf(row)),
    ).toEqual([0, 119])
    expect(rows()[119].textContent).toContain('Same name')
  })

  it('still lets them be typed when the server cannot tell', async () => {
    await openWindow(() => Promise.reject(new TypeError('Failed to fetch')))
    expect(document.querySelector('.fm-fn-error').textContent.trim()).not.toBe('')
    expect(rows().map(row => typed(row).value)).toEqual(FOLDERS)
    expect(button('Rename 0 folders').disabled).toBe(true)
    expect(messages()).toEqual([])
  })
})
