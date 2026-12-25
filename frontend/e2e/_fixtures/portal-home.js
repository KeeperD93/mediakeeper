/**
 * Handlers for the Portal home (/portal) — the thirteen row endpoints, the
 * streaming platforms, plus the two batch calls every row fires once its items land.
 *
 * Each row can be held back by a delay so a test can watch the page while it
 * is still filling: that is when the home used to jump. Delays mirror a cold
 * load, where the banner sources (featured, trending) are among the slowest.
 */
import { jsonResponse } from './api-mocks.js'

const card = (i, prefix) => ({
  id: 1000 + i,
  tmdb_id: 1000 + i,
  title: `${prefix} ${i}`,
  year: '2024',
  media_type: 'movie',
  poster_url: null,
  backdrop: null,
  overview: 'Test overview',
  vote: 7.5,
  availability: 'none',
})

const list = prefix => ({ items: Array.from({ length: 20 }, (_, i) => card(i + 1, prefix)) })

/** Row endpoint, its payload, and how long the server sits on it (ms). */
const ROWS = [
  ['/api/portal/featured', 'Featured', 1200],
  ['/api/portal/catalog/trending', 'Trending', 1400],
  ['/api/portal/top20', 'Top20', 300],
  ['/api/portal/catalog/popular', 'Popular', 400],
  ['/api/portal/catalog/popular-tv', 'PopularTv', 500],
  ['/api/portal/library/recent', 'Recent', 900],
  ['/api/portal/catalog/upcoming', 'Upcoming', 600],
  ['/api/portal/catalog/top-rated-year', 'TopRated', 700],
  ['/api/portal/catalog/recommended-for-me', 'Reco', 1600],
  ['/api/portal/catalog/oscars', 'Oscars', 800],
  ['/api/portal/catalog/family', 'Family', 1000],
  ['/api/portal/catalog/category/animation', 'Animation', 1100],
  ['/api/portal/catalog/because-you-watched', 'Byw', 1500],
]

function bodyFor(path, prefix, { heroTrendCount, emptyRows }) {
  if (emptyRows) {
    if (path === '/api/portal/featured') return { items: [], hero_trend_count: heroTrendCount }
    if (path === '/api/portal/catalog/because-you-watched') return { pivot: null, items: [] }
    return { items: [] }
  }
  if (path === '/api/portal/featured') return { ...list(prefix), hero_trend_count: heroTrendCount }
  if (path === '/api/portal/catalog/because-you-watched') {
    return { pivot: card(1, 'Pivot'), items: list(prefix).items }
  }
  return list(prefix)
}

/**
 * @param {object}  [options]
 * @param {number}  [options.heroTrendCount] 0 hides the banner, as the admin setting does.
 * @param {boolean} [options.emptyRows]      Every endpoint answers with no items.
 * @param {boolean} [options.instant]        Answer at once instead of staggering.
 */
export function portalHomeHandlers({
  heroTrendCount = 10,
  emptyRows = false,
  instant = false,
} = {}) {
  const handlers = ROWS.map(([path, prefix, delay]) => ({
    name: `portal-home${path}`,
    match: url => url.pathname === path,
    handler: async route => {
      if (!instant) await new Promise(resolve => setTimeout(resolve, delay))
      return jsonResponse(bodyFor(path, prefix, { heroTrendCount, emptyRows }))(route)
    },
  }))
  handlers.push({
    name: 'portal-home-platforms',
    match: url => url.pathname === '/api/portal/catalog/platforms',
    handler: jsonResponse({ items: emptyRows ? [] : ['netflix', 'prime', 'disney'] }),
  })
  handlers.push({
    name: 'portal-home-availability',
    match: url => url.pathname === '/api/portal/availability',
    handler: jsonResponse({ items: [] }),
  })
  handlers.push({
    name: 'portal-home-batch-status',
    match: url => url.pathname === '/api/portal/requests/batch-status',
    handler: jsonResponse({ items: {} }),
  })
  return handlers
}
