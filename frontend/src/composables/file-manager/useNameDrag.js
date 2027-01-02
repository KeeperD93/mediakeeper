/** A new name held by the mouse, and the line it is let go on: it goes to that file. */
import { ref } from 'vue'
import { useFileManager } from './useFileManager'

export function useNameDrag() {
  const { named, moveName } = useFileManager()
  // The path of the file whose name is held, and that of the line under the mouse.
  const held = ref(null)
  const target = ref(null)
  const canTake = line => held.value !== null && named.value.has(line.path)

  function holdName(event, path) {
    held.value = path
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', named.value.get(path).name) // Firefox starts no drag without data
  }
  function aim(event, line) {
    if (!canTake(line)) return
    event.preventDefault()
    target.value = line.path
  }
  function letGo(event, line) {
    if (!canTake(line)) return
    event.preventDefault()
    moveName(held.value, line.path)
    held.value = target.value = null
  }

  return { held, target, holdName, aim, letGo }
}
