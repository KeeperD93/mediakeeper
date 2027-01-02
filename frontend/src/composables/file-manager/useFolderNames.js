/** The names proposed for some folders, to be read, changed, and given all at once. */
import { computed, ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { mediaManagerFailureMessage } from '@/composables/mediaManagerErrors'
import { NAME_STATE, NAME_WHY } from '@/constants/fileManager'

/** How many calls a selection may need: each goes on from where the one before stopped. */
const callsFor = nFolders => 5 + Math.ceil(nFolders / 10)
/** Asked together: the first names show while the others are looked for, however many are ticked. */
const TOGETHER = 50

/** ``folders``: their lines in the list. ``naming``: the settings of names, for the language of the titles. */
export function useFolderNames(folders, naming) {
  const { apiPost } = useApi()
  const rows = ref(
    folders.map(({ path, name }) => ({
      path,
      current: name,
      name,
      state: NAME_STATE.WAITING,
      why: null,
      isTicked: false,
    })),
  )
  const isReading = ref(false)
  const error = ref('')

  /** What is certain is ticked, and what was typed meanwhile stays. */
  function fill(found) {
    const told = new Map(found.map(one => [one.path, one]))
    rows.value = rows.value.map(row => {
      if (row.name !== row.current || !told.has(row.path)) return row
      const { name, state, why } = told.get(row.path)
      return { ...row, name: name ?? row.current, state, why, isTicked: state === NAME_STATE.SURE }
    })
    tellApart()
  }

  /** Two folders asked for in two calls can be given one name: what they hold may not be the same at all. */
  function tellApart() {
    const aim = row => `${row.path.slice(0, -row.current.length)}${row.name}`.toLowerCase()
    const asked = rows.value.map(aim)
    rows.value = rows.value.map((row, i) =>
      row.state === NAME_STATE.SURE && asked.indexOf(asked[i]) !== asked.lastIndexOf(asked[i])
        ? { ...row, state: NAME_STATE.CHECK, why: NAME_WHY.SAME_NAME, isTicked: false }
        : row,
    )
  }

  async function read() {
    isReading.value = true
    try {
      const language = naming?.language ?? ''
      for (let from = 0; from < folders.length; from += TOGETHER) {
        const paths = folders.slice(from, from + TOGETHER).map(one => one.path)
        for (let call = 0; call < callsFor(paths.length); call++) {
          const found = await apiPost('/api/media/naming/folders', { paths, language })
          fill(found)
          if (!found.some(one => one.state === NAME_STATE.WAITING)) break
        }
      }
    } catch (e) {
      console.error('[useFolderNames.read]', e)
      error.value = mediaManagerFailureMessage(e)
    } finally {
      isReading.value = false
    }
  }

  /** A name that is typed is ticked; the present one is not given again. */
  function type(row, name) {
    row.name = name
    row.state = NAME_STATE.MINE
    row.why = null
    row.isTicked = Boolean(name.trim()) && name.trim() !== row.current
  }
  const toRename = computed(() =>
    rows.value.filter(one => one.isTicked && one.name.trim() && one.name.trim() !== one.current),
  )

  return { rows, isReading, error, read, type, toRename }
}
