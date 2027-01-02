/** What can be done with one line, in a menu: a right click, or the button at its end. */
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  Clapperboard,
  ClipboardPaste,
  Copy,
  FolderInput,
  FolderOpen,
  FolderUp,
  Info,
  ListPlus,
  Lock,
  Pencil,
  Scissors,
  SkipForward,
  Trash2,
  Undo2,
} from 'lucide-vue-next'
import { useCopy } from '@/composables/useCopy'
import { useToast } from '@/composables/useToast'
import { NAME_STATE, SCOPE } from '@/constants/fileManager'
import { FILE_TYPE } from '@/constants/mediaManager'
import { TOAST_TYPE } from '@/constants/toast'
import { useFileManager } from './useFileManager'

/** What the list does: ``open`` a folder, ``edit`` a name, choose where to ``move``, ``tell`` what a file holds. */
export function useLineMenu({ open, edit, move, tell }) {
  const {
    named,
    wishes,
    wish,
    keepName,
    forgetTyped,
    ticked,
    tickedLines,
    openTogether,
    spot,
    extract,
    deleteThese,
    cut,
    cutThese,
    paste,
  } = useFileManager()
  const { t } = useI18n()
  const { copy } = useCopy()
  const { showToast } = useToast()
  const menu = ref(null)
  // The files a title is being chosen for.
  const titled = ref(null)

  // The menu is closed by then: nothing else says that it is done.
  const copyName = async name => (await copy(name)) && showToast(t('common.copied'), TOAST_TYPE.OK)

  const item = (key, icon, act, more) => ({
    label: t(`fileManager.menu.${key}`),
    icon,
    act,
    ...more,
  })

  /** Those ticked with this line, when it is one of them: what is done to one is done to all. */
  const withTicked = line => (ticked.value.has(line.path) ? tickedLines.value : [line])
  const forBoth = line => [
    { isLine: true },
    ...(line.type === FILE_TYPE.FILE
      ? [item('info', Info, () => tell(line), { keys: t('fileManager.menu.infoKey') })]
      : []),
    item('cut', Scissors, () => cutThese(withTicked(line)), { keys: t('fileManager.menu.cutKey') }),
    item('move', FolderInput, () => move(withTicked(line))),
    item('delete', Trash2, () => deleteThese(withTicked(line)), {
      keys: t('fileManager.menu.deleteKey'),
      isDanger: true,
    }),
  ]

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
      ...(one.name ? [item('copy', Copy, () => copyName(one.name))] : []),
    ]
  }

  function forFolder(line) {
    const tickedHere = tickedLines.value.filter(one => one.place === line.place)
    const folders = tickedHere.filter(one => one.type === FILE_TYPE.FOLDER)
    const some = withTicked(line).filter(one => one.type === FILE_TYPE.FOLDER)
    return [
      item('open', FolderOpen, () => open(line)),
      item('renameFolder', Pencil, () => edit(line), { keys: 'F2' }),
      ...(cut.value.length ? [item('paste', ClipboardPaste, () => paste(line.path))] : []),
      ...(spot.value.scope === SCOPE.FOLDER
        ? [item('extract', FolderUp, () => extract(some))]
        : []),
      ...(ticked.value.has(line.path) && folders.length > 1 && spot.value.place.key === line.place
        ? [item('together', FolderOpen, () => openTogether(tickedHere.map(one => one.name)))]
        : []),
    ]
  }

  function openMenu({ x, y }, line) {
    const own = line.type === FILE_TYPE.FOLDER ? forFolder(line) : forFile(line)
    // Nothing above the rule when a file has no name to change.
    const items = own.length ? [...own, ...forBoth(line)] : forBoth(line).slice(1)
    menu.value = { x, y, label: line.name, items }
  }

  return { menu, titled, openMenu }
}
