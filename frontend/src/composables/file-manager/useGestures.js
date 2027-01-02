/** What is done to the files: asked to the server as a whole, followed until its end, and taken back. */
import { computed, onScopeDispose, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { isAnswerLost, mediaManagerFailureMessage } from '@/composables/mediaManagerErrors'
import {
  GESTURE,
  GESTURE_LINES_MAX,
  GESTURE_STATUS,
  LINE_NOT_DONE,
  LINE_OVER,
  NAME_TAKEN_THERE,
} from '@/constants/fileManager'
import { TOAST_TYPE } from '@/constants/toast'
import { newId } from '@/utils/newId'

const ROUTE = '/api/media/gestures'
const FOLLOW_MS = 1000
/** How long the server may stay silent before the page stops looking: what was asked goes on there. */
const SILENCES_MAX = 20
/** And how many times it may say that it does not know a gesture whose answer was lost. */
const UNKNOWN_MAX = 5
/** What may leave a folder without any video. */
const EMPTIES = [GESTURE.MOVE, GESTURE.EXTRACT, GESTURE.DELETE, GESTURE.TRASH]
const isOpen = one => [GESTURE_STATUS.ASKED, GESTURE_STATUS.RUNNING].includes(one?.status)

/** ``whenOver`` is called with each gesture that is over, and the paths of the files that left. */
export function useGestures(whenOver) {
  const { apiGet, apiPost, apiDelete } = useApi()
  const { showToast } = useToast()
  const { t } = useI18n()

  // The gesture under way, or the last one, until it is put aside.
  const gesture = ref(null)
  const isBusy = computed(() => isOpen(gesture.value))
  // What could not be done, and the files to compare with those of the same name.
  const failures = ref(null)
  const toCompare = ref(null)
  // The folders the last gesture took the last video of, with what they still hold.
  const emptied = ref([])
  let isGone = false
  onScopeDispose(() => (isGone = true))

  const pause = () => new Promise(resolve => setTimeout(resolve, FOLLOW_MS))

  /**
   * Look at a gesture until it is over, whatever answer is lost on the way. ``lost``: what happened to the
   * answer when it was asked: it may still be on its way there, or never have left.
   */
  async function follow(id, lost = null) {
    let silences = 0
    let isKnown = !lost
    while (!isGone) {
      try {
        const found = await apiGet(`${ROUTE}/${id}`)
        gesture.value = found
        isKnown = true
        silences = 0
        if (!isOpen(found)) return found
      } catch (e) {
        silences += 1
        console.error('[useGestures.follow]', e)
        if (isAnswerLost(e) ? silences > SILENCES_MAX : isKnown) throw e
        if (!isKnown && silences > UNKNOWN_MAX) throw lost
      }
      await pause()
    }
    return null
  }

  /** One at a time: says so when another is under way. */
  function isRefused() {
    if (isBusy.value) showToast(t('fileManager.gesture.busy'), TOAST_TYPE.WARN)
    return isBusy.value
  }

  /** Send a gesture and see it to its end. ``null`` when it could not be asked, or the page was left. */
  async function ask(address, body) {
    if (isRefused()) return null
    const { id } = body
    gesture.value = {
      id,
      kind: body.kind ?? GESTURE.UNDO,
      status: GESTURE_STATUS.ASKED,
      total: body.lines?.length ?? 0,
      done: 0,
    }
    let lost = null
    emptied.value = []
    try {
      try {
        gesture.value = await apiPost(address, body)
      } catch (e) {
        // The answer was lost, not what was asked: its identifier tells what became of it.
        if (!isAnswerLost(e)) throw e
        lost = e
      }
      const told = isOpen(gesture.value) ? await follow(id, lost) : gesture.value
      if (told) await settle(told, body.lines)
      return told
    } catch (e) {
      console.error('[useGestures.ask]', e)
      gesture.value = null
      showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR, 8000)
      whenOver(null, [])
      return null
    }
  }

  function run(kind, asked, more = {}) {
    if (asked.length > GESTURE_LINES_MAX) {
      showToast(t('fileManager.gesture.tooMany', { n: GESTURE_LINES_MAX }), TOAST_TYPE.ERR, 8000)
      return null
    }
    return ask(ROUTE, { id: newId(), kind, lines: asked, ...more })
  }

  /** Show what was not done, and what an undo left in the trash. ``asked``: the lines sent from here. */
  async function settle(told, asked = []) {
    const isWhole = told.status === GESTURE_STATUS.DONE && told.kind !== GESTURE.UNDO
    const all = isWhole ? [] : await readLines(told)
    const failed = all.filter(
      one => !LINE_OVER.includes(one.result) || (one.returns && one.left.length),
    )
    const stayed = new Set(failed.map(one => one.path))
    whenOver(
      told,
      asked.map(one => one.path).filter(path => !stayed.has(path)),
    )
    // Put back, a file is never compared with another: it has its place, or waits for it.
    const taken =
      told.kind === GESTURE.UNDO
        ? []
        : failed.filter(
            one =>
              one.result === NAME_TAKEN_THERE &&
              (one.existing || one.can_join || one.existing_beside.length),
          )
    if (taken.length) toCompare.value = { gesture: told, lines: taken }
    // What somebody stopped is no failure: the bar says how many files are left.
    const isLeft = one => told.status === GESTURE_STATUS.STOPPED && one.result === LINE_NOT_DONE
    const others = failed.filter(one => !taken.includes(one) && !isLeft(one))
    if (others.length) failures.value = { gesture: told, lines: others }
    if (told.done && EMPTIES.includes(told.kind)) await lookForEmptied(told)
  }

  async function lookForEmptied({ id }) {
    try {
      const found = await apiGet(`${ROUTE}/${id}/emptied`)
      if (gesture.value?.id === id) emptied.value = found
    } catch (e) {
      // They can be deleted as any other folder.
      console.error('[useGestures.lookForEmptied]', e)
    }
  }

  async function readLines({ id }) {
    try {
      return await apiGet(`${ROUTE}/${id}/lines`)
    } catch (e) {
      console.error('[useGestures.readLines]', e)
      showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR)
      return []
    }
  }

  async function stop() {
    try {
      await apiPost(`${ROUTE}/${gesture.value.id}/stop`)
    } catch (e) {
      console.error('[useGestures.stop]', e)
      showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR)
    }
  }

  const undo = ({ id }) => ask(`${ROUTE}/${id}/undo`, { id: newId() })

  const listGestures = () => apiGet(ROUTE)
  const forgetGestures = () => apiDelete(ROUTE)
  /** Whether what leaves waits in the trash, and for how long. Read each time: somebody may have changed it. */
  async function readTrash() {
    try {
      return await apiGet('/api/duplicates/trash/settings')
    } catch (e) {
      console.error('[useGestures.readTrash]', e)
      showToast(t('duplicates.trash.settingsUnread'), TOAST_TYPE.ERR)
      return null
    }
  }
  const countGoing = paths => apiPost(`${ROUTE}/count`, { paths })

  /** One that began before this page was opened is shown again. */
  async function resume() {
    try {
      const [last] = await listGestures()
      if (!isOpen(last) || gesture.value) return
      gesture.value = last
      const told = await follow(last.id)
      if (told) await settle(told)
    } catch (e) {
      console.error('[useGestures.resume]', e)
    }
  }
  const putAside = () => {
    if (!isBusy.value) gesture.value = null
  }

  return {
    gesture,
    isBusy,
    isRefused,
    failures,
    toCompare,
    emptied,
    run,
    undo,
    stopGesture: stop,
    resume,
    putAside,
    listGestures,
    forgetGestures,
    countGoing,
    readTrash,
    readLines,
  }
}
