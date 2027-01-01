/** One media manager for the whole page: its parts share it, and it goes with the page. */
import { inject, onScopeDispose, provide, ref } from 'vue'
import { useFolder } from './useFolder'
import { useLines } from './useLines'
import { useNames } from './useNames'
import { useNaming } from './useNaming'
import { usePlaces } from './usePlaces'
import { useProposal } from './useProposal'

const FILE_MANAGER = Symbol('file manager')

export function createFileManager() {
  const places = usePlaces()
  const folder = useFolder(places.places)
  const lines = useLines(folder)
  const naming = useNaming()
  const proposing = useProposal(folder, naming.naming)
  const names = useNames(folder, lines, proposing)
  // What each new name changes, under it.
  const showsChanges = ref(false)
  onScopeDispose(proposing.stopNaming)

  const manager = {
    ...places,
    ...folder,
    ...lines,
    ...naming,
    ...proposing,
    ...names,
    showsChanges,
  }
  provide(FILE_MANAGER, manager)
  return manager
}

export const useFileManager = () => inject(FILE_MANAGER)
