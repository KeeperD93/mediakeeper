// The new media manager over a made-up library: every API call mocked.
import { jsonResponse, mockApi } from './api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './portal-auth-mocks.js'

const DAY = 24 * 60 * 60
const now = Math.floor(Date.now() / 1000)
export const SHOW = 'Test Show (2005)'

const named = (path, more) => ({ name: path.split('/').at(-1), path, ...more })
export const folder = (path, season = null) =>
  named(path, { type: 'folder', size: 0, mtime: now - 90 * DAY, season })
export const file = (path, size = 1.4, days = 90) =>
  named(path, { type: 'file', size: size * 1024 ** 3, mtime: now - days * DAY })

const seasons = [1, 2, 3].map(n => ({ name: `Season 0${n}`, season: n }))
const episodes = (season, count) =>
  Array.from({ length: count }, (_, i) =>
    file(
      `/media/series/${SHOW}/Season 0${season}/show.s0${season}e${String(i + 1).padStart(2, '0')}.mkv`,
      1 + i / 10,
    ),
  )
const listing = (items, more = {}) => ({
  items,
  others: [],
  unnamed: 0,
  unreadable: 0,
  siblings: [],
  ...more,
})

/** What each folder holds, by place then by path. */
export const LIBRARY = {
  downloads: {
    '': listing(
      [
        folder('/media/downloads/Test.Show.S03.1080p', 3),
        file('/media/downloads/Test.Movie.2019.1080p.mkv', 8.2, 0),
        file('/media/downloads/Another.Movie.1984.720p.avi', 0.7),
      ],
      { others: [{ name: 'readme.txt', path: '/media/downloads/readme.txt', size: 1200 }] },
    ),
  },
  series: {
    '': listing([folder(`/media/series/${SHOW}`), folder('/media/series/Other Show (2019)')]),
    [SHOW]: listing(
      seasons.map(one => folder(`/media/series/${SHOW}/${one.name}`, one.season)),
      {
        siblings: [
          { name: 'Other Show (2019)', season: null },
          { name: SHOW, season: null },
        ],
      },
    ),
    ...Object.fromEntries(
      seasons.map(one => [
        `${SHOW}/${one.name}`,
        listing(episodes(one.season, 6), { siblings: seasons }),
      ]),
    ),
  },
  films: {
    '': listing(
      Array.from({ length: 400 }, (_, i) =>
        file(`/media/films/Test Movie ${i + 1} (2019).mkv`, 2 + (i % 7)),
      ),
    ),
  },
}
export const PLACES = [
  { key: 'downloads', label: 'Downloads', path: '/media/downloads' },
  { key: 'series', label: 'Series', path: '/media/series' },
  { key: 'films', label: 'Films', path: '/media/films' },
]

export const NAMING = {
  language: '',
  digits: 2,
  series: '{title} - S{season}E{episode} - {name}',
  movie: '{title} ({year})',
  rules: [],
  saved: [],
}
const two = number => String(number).padStart(2, '0')
const SERIES = {
  id: 1,
  title: 'Test Show',
  original: 'Test Show',
  year: '2005',
  poster: '',
  vote: 7.9,
  overview: 'A made-up series.',
  tmdb_url: 'https://www.themoviedb.org/tv/1',
}

// A season of seven episodes, as the server names it. A file whose name tells no number takes its rank.
export function proposeNames({ files, title, season, start, find, replace, naming = NAMING }) {
  const episodes = files.map(({ path, season: own, holds_two: isTwo }, i) => {
    const current = path.split('/').at(-1)
    const [, s, e] = /s(\d+)e(\d+)/.exec(current) ?? []
    const number = Number(e ?? i + 1) + (start === null || start === undefined ? 0 : start - 1)
    const of = own ?? season ?? Number(s ?? 1)
    const last = number + (isTwo ? 1 : 0)
    const words = {
      title: title?.title ?? SERIES.title,
      year: SERIES.year,
      season: two(of),
      episode: isTwo ? `${two(number)}-E${two(last)}` : two(number),
      name: `Part ${number}`,
    }
    const filled = naming.series.replace(/\{(\w+)\}/g, (_, word) => words[word] ?? '')
    const stem = find ? filled.replaceAll(find, replace) : filled
    const why = e ? null : 'by_order'
    return {
      path,
      name: `${stem}.mkv`,
      state: why ? 'check' : `${stem}.mkv` === current ? 'done' : 'sure',
      why,
      title: 0,
      season: of,
      first: number,
      last,
    }
  })
  const there = new Set(episodes.map(one => one.first))
  return {
    files: episodes,
    titles: [
      {
        is_series: true,
        searched: 'Test Show',
        found: title ?? SERIES,
        others: [SERIES, { ...SERIES, id: 2, title: 'Another Test Show', year: '2019' }],
        is_sure: true,
        seasons: [1, 2, 3].map(number => ({
          number,
          name: `Season ${number}`,
          episodes: 7,
          date: '2005-01-01',
        })),
        missing: [1, 2, 3, 4, 5, 6, 7]
          .filter(number => !there.has(number))
          .map(number => ({ season: 1, number, name: `Part ${number}` })),
      },
    ],
    is_silent: false,
    is_partial: false,
  }
}

const GESTURES = '/api/media/gestures'
/**
 * The server that does what is asked to the files: each gesture is over at once, unless ``outcome`` says more.
 * ``emptied`` gives the folders one of them took the last video of.
 */
function gestureServer(outcome, emptied = () => []) {
  const all = []
  const write = (body, more) => {
    const total = body.lines?.length ?? 1
    all.unshift({
      id: body.id,
      kind: 'undo',
      status: 'done',
      origin: 'person',
      by: 'admin',
      asked_at: new Date().toISOString(),
      ended_at: null,
      total,
      done: total,
      undoes: null,
      undoable: body.kind === 'delete' ? 0 : total,
      ...(body.kind && { kind: body.kind }),
      ...more,
      lines: (body.lines ?? []).map(line => ({
        path: line.path,
        after: [
          line.folder ?? line.path.split('/').slice(0, -1).join('/'),
          line.name ?? line.path.split('/').at(-1),
        ].join('/'),
        beside: 0,
        left: [],
        replaced: [],
        lost: [],
        result: 'done',
        blocker: null,
        is_undone: false,
        was: line.seen ?? null,
        existing: null,
        existing_beside: [],
        can_join: false,
        ...more?.line?.(line),
      })),
    })
    return all[0]
  }
  return request => {
    const [id, what] = new URL(request.url()).pathname.slice(GESTURES.length + 1).split('/')
    const body = request.postDataJSON?.()
    if (id === 'count')
      return {
        files: body.paths.length,
        beside: 1,
        folders: 0,
        hidden: 0,
        links: 0,
        complete: true,
        left: [],
        replaced: [],
      }
    if (!id) return request.method() === 'POST' ? write(body, outcome?.(body)) : all
    const one = all.find(gesture => gesture.id === id)
    if (what === 'lines') return one.lines
    if (what === 'emptied') return emptied(one)
    if (what === 'undo') {
      one.undoable = 0
      return write(body, { undoable: 0 })
    }
    return one
  }
}

/**
 * Answers every call of the page and gives back what it sent, method and address first.
 * ``answers`` replaces some of them: a path, and what is answered to its request. ``outcome`` tells how
 * a gesture ends, when it is not done as a whole.
 */
export async function mockFileManager(
  page,
  { version = 'new', answers = {}, locale = 'en', outcome, emptied, isNewcomer = false } = {},
) {
  const sent = []
  await page.addInitScript(
    ([kept, lang, isShown]) => {
      window.localStorage.setItem('mediakeeper_locale', lang)
      if (kept) window.localStorage.setItem('mk_file_manager', kept)
      // The guided tour would stand in the way of every other test.
      if (isShown) window.localStorage.setItem('mk_file_manager_tour', 'true')
    },
    [version, locale, !isNewcomer],
  )
  const all = {
    '/api/auth/me': ADMIN_SIGN_IN_ANSWER,
    '/api/portal/auth/me': ADMIN_SIGN_IN_ANSWER,
    '/api/auth/preferences': request =>
      request.method() === 'GET' ? { file_manager: version } : { success: true },
    '/api/media/naming': request =>
      request.method() === 'GET' ? NAMING : request.postDataJSON().settings,
    '/api/duplicates/trash/settings': { on: true, days: 30 },
    '/api/media/naming/propose': request => proposeNames(request.postDataJSON()),
    '/api/media/naming/folders': request =>
      request.postDataJSON().paths.map(path => ({ path, name: null, state: 'unknown', why: null })),
    '/api/media/homes': request => {
      const { titles, new_series } = request.postDataJSON()
      const place = new_series ?? 'series'
      return titles.map(({ season }) => {
        const inside = `${SHOW}/Season ${two(season)}`
        const is_there = season <= 3
        return { place, folder: `/media/${place}/${inside}`, inside, is_there, is_known: is_there }
      })
    },
    '/api/media/already': request => request.postDataJSON().files.map(() => []),
    '/api/media/categories': PLACES,
    '/api/media/categories/order': request => ({
      categories: request.postDataJSON().keys.map(key => PLACES.find(one => one.key === key)),
    }),
    '/api/media/files/downloads': { items: [], hidden: 0 },
    '/api/media/tags': {},
    '/api/media/browse-dirs': request => {
      const path = new URL(request.url()).searchParams.get('path')
      const names = path === '/' ? ['media'] : ['films', 'photos', 'series']
      return {
        path,
        dirs: names.map(name => ({ name, path: `${path === '/' ? '' : path}/${name}` })),
      }
    },
    ...Object.fromEntries(
      PLACES.map(({ key }) => [
        `/api/media/folder/${key}`,
        request => {
          const query = new URL(request.url()).searchParams
          const [path, open] = [query.get('path'), query.getAll('open')]
          const here = [`/media/${key}`, path].filter(Boolean).join('/')
          if (!open.length)
            return LIBRARY[key][path]
              ? { ...LIBRARY[key][path], here }
              : { error: 'directory_not_found' }
          return listing(
            open.flatMap(name =>
              (LIBRARY[key][[path, name].filter(Boolean).join('/')]?.items ?? []).map(item => ({
                ...item,
                folder: name,
              })),
            ),
          )
        },
      ]),
    ),
    ...answers,
  }
  const gestures = gestureServer(outcome, emptied)
  await mockApi(page, {
    overrides: [
      {
        name: 'gestures',
        match: url => url.pathname.startsWith(GESTURES),
        handler: route => {
          const request = route.request()
          const { pathname } = new URL(request.url())
          if (request.method() !== 'GET')
            sent.push([request.method(), pathname, request.postDataJSON?.()])
          return jsonResponse(gestures(request))(route)
        },
      },
      ...Object.entries(all).map(([path, answer]) => ({
        name: path,
        match: url => decodeURIComponent(url.pathname) === path,
        handler: route => {
          const request = route.request()
          if (request.method() !== 'GET')
            sent.push([request.method(), path, request.postDataJSON?.()])
          return jsonResponse(typeof answer === 'function' ? answer(request) : answer)(route)
        },
      })),
      { name: 'backoffice-shell', match: () => true, handler: jsonResponse({ items: [] }) },
    ],
  })
  return sent
}
