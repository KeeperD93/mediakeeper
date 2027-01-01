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

/**
 * Answers every call of the page and gives back what it sent, method and address first.
 * ``answers`` replaces some of them: a path, and what is answered to its request.
 */
export async function mockFileManager(page, { version = 'new', answers = {}, locale = 'en' } = {}) {
  const sent = []
  await page.addInitScript(
    ([kept, lang]) => {
      window.localStorage.setItem('mediakeeper_locale', lang)
      if (kept) window.localStorage.setItem('mk_file_manager', kept)
    },
    [version, locale],
  )
  const all = {
    '/api/auth/me': ADMIN_SIGN_IN_ANSWER,
    '/api/portal/auth/me': ADMIN_SIGN_IN_ANSWER,
    '/api/auth/preferences': request =>
      request.method() === 'GET' ? { file_manager: version } : { success: true },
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
          if (!open.length) return LIBRARY[key][path] ?? { error: 'directory_not_found' }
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
  await mockApi(page, {
    overrides: [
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
