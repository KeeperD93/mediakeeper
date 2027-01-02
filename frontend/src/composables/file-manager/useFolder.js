/** What the list shows, and the way to go elsewhere. The place is kept in the address of the page. */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useApi } from '@/composables/useApi'
import {
  mediaManagerErrorMessage,
  mediaManagerFailureMessage,
} from '@/composables/mediaManagerErrors'
import { SCOPE } from '@/constants/fileManager'

const EMPTY = Object.freeze({ items: [], others: [], unnamed: 0, unreadable: 0, siblings: [] })

/** The folders of a path, each with its own, to climb back to any of them. */
export function stepsOf(label, path) {
  const names = path ? path.split('/') : []
  return [
    { name: label, path: '' },
    ...names.map((name, i) => ({ name, path: names.slice(0, i + 1).join('/') })),
  ]
}

/** What each list keeps in the address of the page, under names of its own. */
const FIRST = Object.freeze({ place: 'place', path: 'path', open: 'open', all: 'all' })
export const SECOND = Object.freeze({ place: 'place2', path: 'path2', open: 'open2', all: 'all2' })
/** The address without what these names hold. */
export const without = (query, names) =>
  Object.fromEntries(Object.entries(query).filter(([key]) => !Object.values(names).includes(key)))

/** Opens places and folders, with ``places`` from ``usePlaces``, each time at its own ``names``. */
export function useFolder(places, names = FIRST) {
  const route = useRoute()
  const router = useRouter()
  const { apiGet } = useApi()

  const asked = computed(() => {
    const { place, path, open, all } = names
    const query = route.query
    return { place: query[place], path: query[path] ?? '', open: query[open], all: query[all] }
  })
  /** The address with this in the place of what was shown: the other list keeps what is its own. */
  const at = query => ({
    ...without(route.query, names),
    ...Object.fromEntries(Object.entries(query).map(([key, value]) => [names[key], value])),
  })
  /** The same one as long as it says the same: the other list changes the address of the page too. */
  const spot = computed(before => {
    const { place, path, open, all } = asked.value
    const known = places.value.find(one => one.key === place) ?? places.value[0]
    const opened = [open ?? []].flat()
    const now = {
      scope: all ? SCOPE.ALL : opened.length ? SCOPE.TOGETHER : SCOPE.FOLDER,
      place: known,
      // Of a place that is gone, its folders are not those of another one.
      path: known?.key === place ? path : '',
      opened: known?.key === place ? opened : [],
    }
    return JSON.stringify(before) === JSON.stringify(now) ? before : now
  })

  // Without a place, or with one that is gone, the first one: written in the address, it stays open
  // when the tabs change their order.
  watch(
    () => [places.value, asked.value.place, asked.value.all],
    ([all, key, isAll]) => {
      if (isAll || !all.length || all.some(one => one.key === key)) return
      router.replace({ query: at({ place: all[0].key }) })
    },
    { immediate: true },
  )

  const listing = ref(EMPTY)
  const isLoading = ref(false)
  const error = ref('')
  // Places that could not be read, by name, when they are all shown.
  const unreadPlaces = ref([])
  let turn = 0

  async function read({ key, label }, path, opened = []) {
    const query = new URLSearchParams({ path })
    opened.forEach(name => query.append('open', name))
    const found = await apiGet(`/api/media/folder/${key}?${query}`)
    if (found.error) throw Object.assign(new Error(found.error), { code: found.error })
    return {
      ...found,
      items: found.items.map(item => ({ ...item, place: key, placeLabel: label })),
    }
  }

  async function readAll() {
    const answers = await Promise.allSettled(places.value.map(place => read(place, '')))
    const read_ = answers.filter(one => one.status === 'fulfilled').map(one => one.value)
    unreadPlaces.value = places.value
      .filter((_, i) => answers[i].status === 'rejected')
      .map(place => place.label)
    return {
      ...EMPTY,
      items: read_.flatMap(one => one.items),
      others: read_.flatMap(one => one.others),
      unnamed: read_.reduce((sum, one) => sum + one.unnamed, 0),
    }
  }

  /** Read again what is shown. Another place opened meanwhile is the one that counts. */
  async function reload() {
    const mine = ++turn
    const { scope, place, path, opened } = spot.value
    if (!place) return
    isLoading.value = true
    unreadPlaces.value = []
    try {
      const found = scope === SCOPE.ALL ? await readAll() : await read(place, path, opened)
      if (mine !== turn) return
      listing.value = found
      error.value = ''
    } catch (e) {
      if (mine !== turn) return
      console.error('[useFolder.reload]', e)
      listing.value = EMPTY
      error.value = e.code ? mediaManagerErrorMessage(e.code) : mediaManagerFailureMessage(e)
    } finally {
      if (mine === turn) isLoading.value = false
    }
  }

  const go = query => router.push({ query: at(query) })
  const openFolder = (place, path = '') => go({ place, ...(path && { path }) })
  const openAll = () => go({ all: '1' })
  const openTogether = names =>
    go({ place: spot.value.place.key, path: spot.value.path, open: names })

  const steps = computed(() => {
    const { place, path } = spot.value
    return place ? stepsOf(place.label, path) : []
  })
  const climb = () => {
    const { scope, place, path } = spot.value
    if (scope === SCOPE.TOGETHER) return openFolder(place.key, path)
    return path ? openFolder(place.key, steps.value.at(-2).path) : undefined
  }

  /** The folders beside this one, to go from a season to the next without climbing back. */
  const around = computed(() => {
    const { scope, path } = spot.value
    const { siblings } = listing.value
    const at =
      scope === SCOPE.FOLDER ? siblings.findIndex(one => one.name === path.split('/').at(-1)) : -1
    if (at < 0 || siblings.length < 2) return null
    return { all: siblings, at, previous: siblings[at - 1], next: siblings[at + 1] }
  })
  const openSibling = one => {
    if (!one) return
    const { place, path } = spot.value
    openFolder(place.key, [...path.split('/').slice(0, -1), one.name].join('/'))
  }

  watch(
    spot,
    () => {
      listing.value = EMPTY
      reload()
    },
    { immediate: true },
  )

  return {
    spot,
    listing,
    isLoading,
    error,
    unreadPlaces,
    steps,
    around,
    reload,
    openFolder,
    openAll,
    openTogether,
    climb,
    openSibling,
  }
}
