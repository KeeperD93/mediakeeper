/** One media manager for the whole page: its parts share it, and it goes with the page. */
import { computed, inject, onScopeDispose, provide, ref, shallowRef, watchEffect } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { GESTURE } from '@/constants/fileManager'
import { useActions } from './useActions'
import { useCut } from './useCut'
import { useFileDrag } from './useFileDrag'
import { SECOND, useFolder, without } from './useFolder'
import { useGestures } from './useGestures'
import { useLines } from './useLines'
import { useNames } from './useNames'
import { useNaming } from './useNaming'
import { usePlaces } from './usePlaces'
import { useProposal } from './useProposal'

const FILE_MANAGER = Symbol('file manager')

export function createFileManager() {
  const places = usePlaces()
  // The lists that are open, one or two, and the one that is being used.
  const panes = shallowRef([])
  const active = shallowRef(null)
  const facing = computed(() => panes.value.find(one => one !== active.value))
  const shared = {
    ...places,
    ...useGestures((told, left) => panes.value.forEach(one => one.settle(told, left))),
    ...useFileDrag(),
    ...useCut(),
    ...useTwoFolders(places.places),
    ...useNaming(),
    panes,
    active,
    facing,
    // What each new name changes, under it.
    showsChanges: ref(false),
  }
  const manager = createPane(shared, useFolder(places.places), shared.isDuo)
  provide(FILE_MANAGER, manager)
  return manager
}

/** The folder opened beside the first one: the same places and gestures, a list of its own, and no new names. */
export function createSecondFolder() {
  const shared = useFileManager()
  const pane = createPane(shared, useFolder(shared.places, SECOND), ref(true))
  provide(FILE_MANAGER, pane)
  return pane
}

/** A list and what is done with it. ``isOff``: its files are given no new names. */
function createPane(shared, folder, isOff) {
  // Whether the list only shows the files whose names are still to change.
  const hidesSettled = ref(false)
  const hidden = ref(new Set())
  const lines = useLines(folder, hidden)
  const proposing = useProposal(folder, shared.naming, isOff)
  const names = useNames(folder, lines, proposing)
  watchEffect(() => (hidden.value = hidesSettled.value ? names.settled.value : new Set()))
  const actions = useActions(folder, lines, names, shared)

  /** After a gesture, done from here or not. ``left``: the paths of the files that are no longer there. */
  function settle(told, left) {
    // Another file may come under the name these left: what was typed is not for it.
    names.forgetNames(left)
    // What was just taken out of a folder is ticked as if it had been there; elsewhere, what was unticked stays so.
    if (told?.kind === GESTURE.EXTRACT) lines.letPageTick()
    folder.reload()
  }

  const pane = {
    ...shared,
    ...folder,
    ...lines,
    ...proposing,
    ...names,
    ...actions,
    hidesSettled,
    settle,
  }
  shared.panes.value = [...shared.panes.value, pane]
  shared.active.value ??= pane
  onScopeDispose(() => {
    proposing.stopNaming()
    shared.panes.value = shared.panes.value.filter(one => one !== pane)
    if (shared.active.value === pane) shared.active.value = shared.panes.value[0] ?? null
  })
  return pane
}

/** Whether a second folder is open beside the first: the address says so, with what it shows. */
function useTwoFolders(places) {
  const route = useRoute()
  const router = useRouter()
  const isDuo = computed(() => SECOND.place in route.query)
  function toggleDuo() {
    const query = without(route.query, SECOND)
    if (isDuo.value) return router.push({ query })
    // To move files from one to the other, they rather show two places.
    const other = places.value.find(one => one.key !== query.place) ?? places.value[0]
    return router.push({ query: { ...query, [SECOND.place]: other?.key ?? '' } })
  }
  return { isDuo, toggleDuo }
}

export const useFileManager = () => inject(FILE_MANAGER)
