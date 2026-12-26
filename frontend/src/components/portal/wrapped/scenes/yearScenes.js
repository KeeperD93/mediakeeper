/** The scenes of the year in review, in their order, and when each has something to tell. */
import { YEAR_SCENE } from '@/constants/yearInReview'
import { recordsOf } from '@/utils/portal/yearRecords'
import SceneCard from './SceneCard.vue'
import SceneDays from './SceneDays.vue'
import SceneFavorites from './SceneFavorites.vue'
import SceneGenres from './SceneGenres.vue'
import SceneHours from './SceneHours.vue'
import SceneMonths from './SceneMonths.vue'
import SceneOpening from './SceneOpening.vue'
import SceneRecords from './SceneRecords.vue'
import SceneRival from './SceneRival.vue'
import SceneRoots from './SceneRoots.vue'
import SceneTrophies from './SceneTrophies.vue'

const words = 'portal.wrapped.scenes.title'
const watched = months => months.filter(month => month.title).length
const differentTitles = months =>
  new Set(
    months.flatMap(({ title }) =>
      title ? `${title.media_type} ${title.tmdb_id ?? title.title}` : [],
    ),
  ).size
// Kinds of viewer whose name says when they watch.
const HOURS_KINDS = ['night_owl', 'early_bird']

const SCENES = [
  {
    name: YEAR_SCENE.OPENING,
    component: SceneOpening,
    tells: () => true,
    title: (t, { year }) => String(year),
  },
  {
    name: YEAR_SCENE.DAYS,
    component: SceneDays,
    tells: ({ days }) => days.some(Boolean),
    title: t => t(`${words}.days`),
  },
  {
    name: YEAR_SCENE.HOURS,
    component: SceneHours,
    tells: ({ hours }) => hours.flat().some(Boolean),
    title: (t, { viewer }) =>
      t(`${words}.${HOURS_KINDS.includes(viewer) ? `hoursOf.${viewer}` : 'hours'}`),
  },
  {
    name: YEAR_SCENE.MONTHS,
    component: SceneMonths,
    tells: ({ months }) => watched(months) > 1,
    title: (t, { months }) =>
      t(`${words}.${differentTitles(months) === 12 ? 'twelveMonths' : 'months'}`),
  },
  {
    name: YEAR_SCENE.FAVORITES,
    component: SceneFavorites,
    tells: ({ top_movies: movies, top_series: series }) => movies.length + series.length > 0,
    title: t => t(`${words}.favorites`),
  },
  {
    name: YEAR_SCENE.RECORDS,
    component: SceneRecords,
    // Everybody has a longest sitting and a first title: alone, they make no scene.
    tells: review => countOf(review) > 2,
    title: t => t(`${words}.records`),
  },
  {
    name: YEAR_SCENE.RIVAL,
    component: SceneRival,
    tells: ({ has_rival: hasRival }) => hasRival,
    title: t => t(`${words}.rival`),
  },
  {
    name: YEAR_SCENE.GENRES,
    component: SceneGenres,
    tells: ({ genres }) => genres.length > 1,
    title: t => t(`${words}.genres`),
  },
  {
    name: YEAR_SCENE.ROOTS,
    component: SceneRoots,
    tells: ({ roots }) => roots.decades.length > 1,
    title: (t, { roots: { decades, languages } }) =>
      [
        t(`${words}.decades`, { n: decades.length }, decades.length),
        languages.length > 1 && t(`${words}.languages`, { n: languages.length }, languages.length),
      ]
        .filter(Boolean)
        .join(', '),
  },
  {
    name: YEAR_SCENE.TROPHIES,
    component: SceneTrophies,
    tells: ({ trophies }) => trophies.count > 0,
    title: (t, { trophies: { count } }) => t(`${words}.trophies`, { n: count }, count),
  },
  {
    name: YEAR_SCENE.CARD,
    component: SceneCard,
    tells: () => true,
    title: (t, { viewer }) => t(`portal.wrapped.viewer.${viewer}.name`),
  },
]

// How many records there are: their words do not matter here.
const wordless = () => ''
const countOf = review =>
  recordsOf(review, wordless, { time: wordless, day: wordless, counted: wordless }).length

/** A scene without anything to tell does not exist: three movies make a short and whole year. */
export const scenesOf = review => SCENES.filter(scene => scene.tells(review))
