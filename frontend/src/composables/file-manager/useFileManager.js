/** One media manager for the whole page: its parts share it, and it goes with the page. */
import { inject, provide } from 'vue'
import { useFolder } from './useFolder'
import { useLines } from './useLines'
import { usePlaces } from './usePlaces'

const FILE_MANAGER = Symbol('file manager')

export function createFileManager() {
  const places = usePlaces()
  const folder = useFolder(places.places)
  const lines = useLines(folder)
  const manager = { ...places, ...folder, ...lines }
  provide(FILE_MANAGER, manager)
  return manager
}

export const useFileManager = () => inject(FILE_MANAGER)
