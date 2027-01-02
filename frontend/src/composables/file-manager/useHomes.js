/** Where the files of a selection belong: in the folder their title has, or in one made for it. */
import { computed, ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { mediaManagerFailureMessage } from '@/composables/mediaManagerErrors'
import { KIND } from '@/constants/fileManager'
import { useFileManager } from './useFileManager'
import { keepUsual, readUsual } from './recentPlaces'

export function useHomes(lines) {
  const { places, spot, named, proposal, naming } = useFileManager()
  const { apiPost } = useApi()

  // What the server must know of each file. Nothing can be said of one whose title was not found.
  const audios = new Map()
  const titled = lines.flatMap(line => {
    const one = named.value.get(line.path)
    const title = one && proposal.value?.titles[one.title]
    if (!title?.found) return []
    const { is_series: isSeries, found } = title
    // One folder for a season, even when one of its files does not say the same.
    const season = `${one.title}/${one.season}`
    if (!audios.get(season)) audios.set(season, one.audio ?? '')
    return [
      {
        line,
        title: {
          title: found.title,
          original: found.original ?? '',
          year: found.year ? Number(found.year) : null,
          is_series: isSeries,
          season: isSeries ? (one.season ?? null) : null,
        },
        season,
      },
    ]
  })
  titled.forEach(one => (one.title.audio = audios.get(one.season)))
  const kindOf = title => (title.is_series ? KIND.SERIES : KIND.FILMS)

  /** Where new titles of this kind went last time. At first, the server looks for the likeliest place. */
  const usualPlace = kind => places.value.find(one => one.key === readUsual(kind))?.key ?? null
  const newPlaces = ref({
    [KIND.SERIES]: usualPlace(KIND.SERIES),
    [KIND.FILMS]: usualPlace(KIND.FILMS),
  })

  // The folders, each with the files that go there.
  const homes = ref([])
  // The kinds that have titles without a folder yet: somebody says where these go.
  const toSay = ref([])
  const isReading = ref(false)
  const error = ref('')
  const nFiles = computed(() => homes.value.reduce((sum, one) => sum + one.lines.length, 0))

  let turn = 0
  async function look() {
    if (!titled.length) return
    const mine = ++turn
    const asked = new Map(titled.map(({ title }) => [JSON.stringify(title), title]))
    isReading.value = true
    error.value = ''
    try {
      const found = await apiPost('/api/media/homes', {
        titles: [...asked.values()],
        here: spot.value.place.key,
        new_series: newPlaces.value[KIND.SERIES],
        new_films: newPlaces.value[KIND.FILMS],
        language: naming.value?.language ?? '',
      })
      if (mine !== turn) return
      show(new Map([...asked.keys()].map((key, i) => [key, found[i]])))
    } catch (e) {
      if (mine !== turn) return
      console.error('[useHomes.look]', e)
      homes.value = []
      error.value = mediaManagerFailureMessage(e)
    } finally {
      if (mine === turn) isReading.value = false
    }
  }

  function show(byTitle) {
    const byFolder = new Map()
    const kinds = new Map()
    for (const { line, title } of titled) {
      const home = byTitle.get(JSON.stringify(title))
      if (!home?.is_known) kinds.set(kindOf(title), home?.place)
      if (!home) continue
      const one = byFolder.get(home.folder) ?? { ...home, lines: [] }
      one.lines.push(line)
      byFolder.set(home.folder, one)
    }
    homes.value = [...byFolder.values()]
    toSay.value = [...kinds.keys()]
    kinds.forEach((place, kind) => {
      if (place) newPlaces.value[kind] = place
    })
  }

  function choosePlace(kind, place) {
    newPlaces.value = { ...newPlaces.value, [kind]: place }
    look()
  }
  const keepPlaces = () => toSay.value.forEach(kind => keepUsual(kind, newPlaces.value[kind]))

  return { homes, newPlaces, toSay, nFiles, isReading, error, look, choosePlace, keepPlaces }
}
