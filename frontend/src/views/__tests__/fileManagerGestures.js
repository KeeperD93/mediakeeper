/** What the tests of the gestures share: a folder of files, and a server that does what it is asked. */
import { afterEach, beforeEach, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import { click, file, listing, openFileManager } from './fileManagerPage'

export const FOLDER = '/media/downloads'
export const ROUTE = '/api/media/gestures'
export const POST = `POST ${ROUTE}`
const found = id => ({ id, title: 'Show', original: 'Show', year: '2005', poster: '' })
/** The names proposed for these files, all sure. */
export const proposing = lines => ({
  files: Object.entries(lines).map(([name, proposed], i) => ({
    path: `${FOLDER}/${name}`,
    name: proposed,
    state: proposed === name ? 'done' : 'sure',
    why: null,
    title: 0,
    season: 1,
    first: i + 1,
    last: i + 1,
    // Only the second one says it.
    audio: i === 1 ? 'MULTI' : '',
  })),
  titles: [
    {
      is_series: true,
      searched: 'Show',
      found: found(1),
      others: [],
      is_sure: true,
      seasons: [],
      missing: [],
    },
  ],
  is_silent: false,
  is_partial: false,
})
export const told = ({ id, kind, lines }, more = {}) => ({
  id,
  kind,
  status: 'done',
  origin: 'person',
  by: 'admin',
  asked_at: '2027-01-02T10:00:00Z',
  ended_at: null,
  total: lines.length,
  done: lines.length,
  undoes: null,
  undoable: lines.length,
  ...more,
})
export const ended = (path, more) => ({
  path,
  after: null,
  beside: 0,
  left: [],
  returns: false,
  replaced: [],
  lost: [],
  result: 'done',
  blocker: null,
  is_undone: false,
  was: null,
  existing: null,
  existing_beside: [],
  can_join: false,
  ...more,
})
export const dialog = () => document.querySelector('.mk-confirm-overlay')
export const answerYes = () => click(document.querySelector('.mk-confirm-btn-confirm'))
export const bar = () => document.querySelector('.fm-actions')?.textContent ?? ''
export const seconds = async n => {
  await vi.advanceTimersByTimeAsync(n * 1000)
  await flushPromises()
}

let page
/** What was asked about gestures, in order. */
export const gestures = () => page.sent.filter(([, address]) => address.startsWith(ROUTE))

/** What the server answers, by route: to change it once the page is open. */
export const server = () => page.server

/** Open a folder that holds these files, named as said, over a server that does what it is asked. */
export async function open(files, answers = {}, query) {
  page = await openFileManager(
    {
      '/api/media/folder/downloads': () =>
        listing(
          Object.keys(files).map(name => file(`${FOLDER}/${name}`)),
          { here: FOLDER },
        ),
      '/api/media/naming/propose': () => proposing(files),
      [`GET ${ROUTE}`]: [],
      [POST]: (_, body) => told(body),
      ...answers,
    },
    query,
  )
  await seconds(0.3)
  return page
}

export function useGestureBench() {
  beforeEach(() => {
    i18n.global.locale.value = 'en'
    localStorage.clear()
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  })
  afterEach(() => {
    page?.close()
    vi.useRealTimers()
  })
}
