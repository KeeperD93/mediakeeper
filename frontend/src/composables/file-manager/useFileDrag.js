/** Files held by the mouse, from any list of the page, and the folder they would go to. */
import { ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'

const folderOf = path => path.slice(0, path.lastIndexOf('/'))
const isWithin = (path, folder) => path === folder || path.startsWith(`${folder}/`)

export function useFileDrag() {
  const { t } = useI18n()
  const heldFiles = shallowRef(null)
  // The path of the folder under the mouse, when they can go there.
  const over = ref(null)
  // What follows the mouse when there are several.
  const badge = ref(null)

  function holdFiles(event, some) {
    heldFiles.value = some
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', some.map(line => line.name).join('\n')) // Firefox starts no drag without data
    if (some.length < 2 || !badge.value) return
    badge.value.textContent = t('fileManager.drag.many', { n: some.length }, some.length)
    event.dataTransfer.setDragImage(badge.value, 0, 0)
  }
  const letFilesGo = () => (heldFiles.value = over.value = null)

  /** Not where they all are already, nor inside one of them. */
  const canGoTo = path =>
    Boolean(path && heldFiles.value) &&
    !heldFiles.value.some(line => isWithin(path, line.path)) &&
    heldFiles.value.some(line => folderOf(line.path) !== path)

  function overFolder(event, path) {
    if (!canGoTo(path)) return
    event.preventDefault()
    event.stopPropagation()
    over.value = path
  }
  /** The files let go on this folder, if they can go there. */
  function takeFiles(event, path) {
    if (!canGoTo(path)) return null
    event.preventDefault()
    event.stopPropagation()
    const some = heldFiles.value
    letFilesGo()
    return some
  }

  return { heldFiles, over, badge, holdFiles, letFilesGo, overFolder, takeFiles }
}
