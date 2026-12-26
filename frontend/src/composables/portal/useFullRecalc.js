import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { usePortalAdminDebug } from '@/composables/portal/usePortalAdminDebug'
import { useRecalcAwaited } from '@/composables/portal/useRecalcAwaited'
import {
  RECALC_FOLLOW_MS,
  RECALC_LOOK_AGAIN_MS,
  RECALC_STATE,
  RECALC_WORK,
} from '@/constants/fullRecalc'
import { answerLost } from '@/utils/lostAnswer'

const keptKey = (userId, trophyId) => `${userId}:${trophyId}`

/**
 * The full recalculation as the server tells it: it goes on behind the page, that asks again and
 * again how far it is, and finds it where it was once closed and opened again.
 * `onChanged` is called once the trophies and the XP of the members may have moved.
 */
export function useFullRecalc(onChanged) {
  const api = usePortalAdminDebug()
  const { hear: hearAwaited } = useRecalcAwaited()

  const status = ref(null)
  // What it lacks to see everything: null until the server told.
  const readiness = ref(null)
  const simulation = ref(null)
  // What the simulation takes back and the administrator leaves.
  const kept = ref(new Map())
  // The server did not answer the last question.
  const isLost = ref(false)
  // Why what was just asked for did not start, by its code.
  const refusal = ref('')
  const isAsking = ref(false)

  const job = computed(() => status.value?.job ?? null)
  const isRunning = computed(() => job.value?.state === RECALC_STATE.RUNNING)

  let timer = null
  let isGone = false
  let turn = 0

  function askAgainLater() {
    clearTimeout(timer)
    if (isGone) return
    const soon = isRunning.value || isLost.value || !status.value
    timer = setTimeout(load, soon ? RECALC_FOLLOW_MS : RECALC_LOOK_AGAIN_MS)
  }

  /** The answer to the last question alone: an older one would tell of before it. */
  async function hear(question) {
    const mine = ++turn
    const told = await question()
    if (mine === turn) await take(told)
  }

  async function load() {
    clearTimeout(timer)
    try {
      await hear(api.getFullRecalc)
      isLost.value = false
    } catch (err) {
      console.error('[useFullRecalc.load]', err)
      isLost.value = true
    }
    if (!isRunning.value && !isLost.value) await loadReadiness()
    askAgainLater()
  }

  async function loadReadiness() {
    try {
      readiness.value = await api.getFullRecalcReadiness()
    } catch (err) {
      // The server refuses by itself what it would have said.
      console.error('[useFullRecalc.loadReadiness]', err)
      readiness.value = null
    }
  }

  async function take(told) {
    const wasRunning = isRunning.value && job.value.work
    status.value = told
    hearAwaited(told)
    if (!told.has_simulation) forgetSimulation()
    else if (!isRunning.value && isAnother(told.job)) await loadSimulation()
    if (wasRunning && wasRunning !== RECALC_WORK.SIMULATE && !isRunning.value) onChanged()
  }

  const isAnother = last =>
    !simulation.value ||
    (last?.work === RECALC_WORK.SIMULATE &&
      last.state === RECALC_STATE.DONE &&
      last.as_of !== simulation.value.as_of)

  async function loadSimulation() {
    const found = await api.getFullRecalcSimulation()
    forgetSimulation()
    simulation.value = found
  }

  function forgetSimulation() {
    simulation.value = null
    kept.value = new Map()
  }

  async function ask(send) {
    isAsking.value = true
    refusal.value = ''
    try {
      await hear(send)
    } catch (err) {
      console.error('[useFullRecalc.ask]', err)
      // Refused as something else runs, or begun although the answer was lost: the server says it.
      await load()
      refusal.value = answerLost(err) && isRunning.value ? '' : err.message
    } finally {
      isAsking.value = false
      askAgainLater()
    }
  }

  const simulate = () => ask(api.simulateFullRecalc)
  const apply = () => {
    const { as_of: asOf, plan } = simulation.value
    return ask(() => api.applyFullRecalc(asOf, plan, [...kept.value.values()]))
  }
  const undo = () => ask(() => api.undoFullRecalc(status.value.undoable.as_of))

  const isKept = (userId, trophyId) => kept.value.has(keptKey(userId, trophyId))

  function keep(userId, trophyId, isLeft) {
    const key = keptKey(userId, trophyId)
    if (isLeft) kept.value.set(key, { user_id: userId, achievement_id: trophyId })
    else kept.value.delete(key)
  }

  onMounted(load)
  onBeforeUnmount(() => {
    isGone = true
    clearTimeout(timer)
  })

  return {
    status,
    job,
    isRunning,
    isLost,
    isAsking,
    refusal,
    readiness,
    simulation,
    kept,
    isKept,
    keep,
    load,
    simulate,
    apply,
    undo,
  }
}
