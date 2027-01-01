/** What can be done with one line, in a menu: a right click, or the button at its end. */
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  Clapperboard,
  Copy,
  FolderOpen,
  ListPlus,
  Lock,
  Pencil,
  SkipForward,
  Undo2,
} from 'lucide-vue-next'
import { useCopy } from '@/composables/useCopy'
import { NAME_STATE } from '@/constants/fileManager'
import { FILE_TYPE } from '@/constants/mediaManager'
import { useFileManager } from './useFileManager'

/** ``open`` and ``edit`` are done by the list: opening a folder, and writing in the name of a line. */
export function useLineMenu({ open, edit }) {
  const { named, wishes, wish, keepName, forgetTyped, ticked, tickedLines, openTogether, spot } =
    useFileManager()
  const { t } = useI18n()
  const { copy } = useCopy()
  const menu = ref(null)
  // The files a title is being chosen for.
  const titled = ref(null)

  const item = (key, icon, act, more) => ({
    label: t(`fileManager.menu.${key}`),
    icon,
    act,
    ...more,
  })

  function forFile(line) {
    const { path } = line
    const one = named.value.get(path)
    if (!one) return []
    const { season, first } = one
    const { skips_one: skips, holds_two: two } = wishes.value.get(path) ?? {}
    // Those ticked with it, when it is one of them.
    const together = ticked.value.has(path)
      ? tickedLines.value.filter(other => named.value.has(other.path)).map(other => other.path)
      : [path]
    const isKept = one.state === NAME_STATE.KEPT
    const isEpisode = season !== null && season !== undefined && first !== null
    return [
      item('rename', Pencil, () => edit(line), { keys: 'F2' }),
      item('title', Clapperboard, () => (titled.value = together)),
      ...(isEpisode
        ? [
            item(two ? 'holdsOne' : 'holdsTwo', ListPlus, () => wish(path, { holds_two: !two })),
            item(skips ? 'skipsNone' : 'skipsOne', SkipForward, () =>
              wish(path, { skips_one: !skips }),
            ),
          ]
        : []),
      item(isKept ? 'name' : 'keep', Lock, () => keepName(path, !isKept)),
      ...(one.state === NAME_STATE.MINE ? [item('proposed', Undo2, () => forgetTyped(path))] : []),
      ...(one.name ? [item('copy', Copy, () => copy(one.name))] : []),
    ]
  }

  function forFolder(line) {
    const folders = tickedLines.value.filter(
      one => one.type === FILE_TYPE.FOLDER && one.place === line.place,
    )
    return [
      item('open', FolderOpen, () => open(line)),
      ...(ticked.value.has(line.path) && folders.length > 1 && spot.value.place.key === line.place
        ? [item('together', FolderOpen, () => openTogether(folders.map(one => one.name)))]
        : []),
    ]
  }

  function openMenu({ x, y }, line) {
    const items = line.type === FILE_TYPE.FOLDER ? forFolder(line) : forFile(line)
    if (items.length) menu.value = { x, y, label: line.name, items }
  }

  return { menu, titled, openMenu }
}
