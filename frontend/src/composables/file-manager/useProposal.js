/** The names the server proposes for the files of the list, asked again at each change. */
import { computed, ref, watch } from 'vue'
import { useApi } from '@/composables/useApi'
import { NAMED_AT_ONCE, NAME_CASE, NAME_STATE, SCOPE } from '@/constants/fileManager'
import { FILE_TYPE } from '@/constants/mediaManager'

/** The time for a word to be typed before the server is asked. */
const PAUSE_MS = 250
/** Each call goes on from where the one before stopped: how many may bring no new name before the page gives up. */
const IDLE_CALLS_MAX = 5

const AS_READ = Object.freeze({
  title: null,
  season: null,
  start: null,
  find: '',
  replace: '',
  spaces: false,
  case: NAME_CASE.AS_IS,
})

/** ``isOff``: where files are only moved, none of them is given a name. */
export function useProposal(folder, naming, isOff) {
  const { apiPost } = useApi()
  // What is asked of them all, then what was decided for some, by path.
  const wanted = ref({ ...AS_READ })
  const wishes = ref(new Map())
  const proposal = ref(null)
  const isNaming = ref(false)
  const hasFailed = ref(false)
  // A long list, or that of every place, asks a lot of TMDB: only once wanted.
  const isAskedFor = ref(false)

  const files = computed(() =>
    isOff.value ? [] : folder.listing.value.items.filter(one => one.type === FILE_TYPE.FILE),
  )
  const isTooLong = computed(
    () => folder.spot.value.scope === SCOPE.ALL || files.value.length > NAMED_AT_ONCE,
  )
  const waitsForConsent = computed(
    () => isTooLong.value && !isAskedFor.value && files.value.length > 0,
  )

  let turn = 0
  let timer
  function forget() {
    turn++
    clearTimeout(timer)
    isNaming.value = false
  }

  async function ask(mine) {
    const body = {
      ...wanted.value,
      files: files.value.map(({ path }) => ({ path, ...wishes.value.get(path) })),
      ...(naming.value && { naming: naming.value }),
    }
    try {
      let waiting = Infinity
      for (let idle = 0; idle < IDLE_CALLS_MAX;) {
        const found = await apiPost('/api/media/naming/propose', body)
        if (mine !== turn) return
        proposal.value = found
        hasFailed.value = false
        if (!found.is_partial) break
        const left = found.files.filter(one => one.state === NAME_STATE.WAITING).length
        idle = left < waiting ? 0 : idle + 1
        waiting = Math.min(waiting, left)
      }
    } catch (e) {
      if (mine !== turn) return
      console.error('[useProposal.ask]', e)
      // The names shown before stay: they are still those of these files.
      hasFailed.value = true
    }
    isNaming.value = false
  }

  function propose(pause = 0) {
    forget()
    if (!files.value.length || waitsForConsent.value) {
      proposal.value = null
      return
    }
    isNaming.value = true
    const mine = turn
    timer = setTimeout(() => ask(mine), pause)
  }

  /** Give up what was decided by hand, and take the names as they were proposed. */
  const startOver = () => {
    wanted.value = { ...AS_READ }
    wishes.value = new Map()
  }
  const wish = (path, changes) => {
    const all = new Map(wishes.value)
    all.set(path, { ...all.get(path), ...changes })
    wishes.value = all
  }
  /** Files left: what was decided for them is not for another that takes their name, nor is the name they were given. */
  const forgetFiles = paths => {
    if (!paths.length) return
    wishes.value = new Map([...wishes.value].filter(([path]) => !paths.includes(path)))
    proposal.value = null
  }
  const nameAll = () => {
    isAskedFor.value = true
    propose()
  }

  watch(folder.spot, () => {
    forget()
    proposal.value = null
    isAskedFor.value = false
    startOver()
  })
  watch(files, () => propose())
  watch([wanted, wishes, naming], () => propose(PAUSE_MS), { deep: true })

  const isChanged = computed(
    () => wishes.value.size > 0 || JSON.stringify(wanted.value) !== JSON.stringify(AS_READ),
  )

  return {
    files,
    wanted,
    wishes,
    wish,
    proposal,
    isNaming,
    hasFailed,
    waitsForConsent,
    nameAll,
    propose,
    startOver,
    forgetFiles,
    isChanged,
    stopNaming: forget,
  }
}
