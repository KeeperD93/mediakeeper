/** What the buttons, the keys and the menus do with the files: renamed, moved, taken out, deleted. */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import {
  mediaManagerErrorMessage,
  mediaManagerFailureMessage,
} from '@/composables/mediaManagerErrors'
import { GESTURE } from '@/constants/fileManager'
import { FILE_TYPE } from '@/constants/mediaManager'
import { TOAST_TYPE } from '@/constants/toast'

const isFolder = line => line.type === FILE_TYPE.FOLDER
/** The file as it is shown: another one that took its place since is left alone. */
const seenOf = line => (isFolder(line) ? {} : { seen: { size: line.size, mtime: line.mtime } })

export function useActions(folder, lines, names, gestures) {
  const { apiGet } = useApi()
  const { showToast } = useToast()
  const { t } = useI18n()
  const confirm = useConfirm()

  const fail = (where, e) => {
    console.error(`[useActions.${where}]`, e)
    showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR)
  }

  /** The ticked files that would change name, each with the name it shows. */
  const renameHere = () =>
    gestures.run(
      GESTURE.RENAME,
      names.toRename.value.map(line => ({
        path: line.path,
        name: names.named.value.get(line.path).name,
        ...seenOf(line),
      })),
    )

  /** Put these files and folders in another folder, with their new names when asked to. */
  const moveTo = (target, some = lines.tickedLines.value, { withNames = false } = {}) =>
    gestures.run(
      GESTURE.MOVE,
      some.map(line => ({
        path: line.path,
        folder: target,
        ...(withNames && { name: names.named.value.get(line.path)?.name ?? line.name }),
        ...seenOf(line),
      })),
    )

  /** Put each file in the folder found for it, under its new name. */
  const putAwayAt = homes =>
    gestures.run(
      GESTURE.MOVE,
      homes.flatMap(home =>
        home.lines.map(line => ({
          path: line.path,
          folder: home.folder,
          name: names.named.value.get(line.path)?.name ?? line.name,
          ...seenOf(line),
        })),
      ),
    )

  /** Take the files out of these folders, beside them. What is no video stays, and is told. */
  async function extract(some = tickedFolders.value) {
    if (gestures.isRefused()) return null
    const { here, place, path } = { here: folder.listing.value.here, ...folder.spot.value }
    const query = new URLSearchParams({ path })
    some.forEach(line => query.append('open', line.name))
    try {
      const found = await apiGet(`/api/media/folder/${place.key}?${query}`)
      if (found.error) return showToast(mediaManagerErrorMessage(found.error), TOAST_TYPE.ERR)
      if (!found.items.length) return showToast(t('fileManager.extract.nothing'), TOAST_TYPE.WARN)
      const stays = found.others.length + found.unnamed
      const isAgreed = await confirm({
        title: t('fileManager.extract.title', { n: found.items.length }, found.items.length),
        message: stays
          ? t('fileManager.extract.stays', { n: stays }, stays)
          : t('fileManager.extract.message'),
        items: found.items.map(line => `${line.folder}/${line.name}`),
        confirmLabel: t('fileManager.extract.do'),
      })
      if (!isAgreed) return null
      return gestures.run(
        GESTURE.EXTRACT,
        found.items.map(line => ({ path: line.path, folder: here, ...seenOf(line) })),
      )
    } catch (e) {
      return fail('extract', e)
    }
  }

  /** Delete for good, once the person has read how many files go. */
  async function deleteThese(some = lines.tickedLines.value) {
    if (!some.length || gestures.isRefused()) return null
    const paths = some.map(line => line.path)
    let counted
    const count = gestures.countGoing(paths).then(
      found => {
        counted = found
        return sentenceOf(found)
      },
      e => {
        console.error('[useActions.deleteThese]', e)
        return t('fileManager.delete.notCounted')
      },
    )
    const isAgreed = await confirm({
      title: t('fileManager.delete.title', { n: some.length }, some.length),
      message: t('fileManager.delete.message'),
      items: some.map(line => line.name),
      detail: { pending: t('fileManager.delete.counting'), text: count },
      confirmLabel: t('common.delete'),
      variant: 'danger',
    })
    if (!isAgreed) return null
    return gestures.run(
      GESTURE.DELETE,
      some.map(line => ({ path: line.path, ...seenOf(line) })),
      counted ? { expected_files: counted.files } : {},
    )
  }

  function sentenceOf({ files, beside, folders, hidden, links, complete, left }) {
    return [
      folders && t('fileManager.delete.inFolders', { n: files, hidden }, files),
      !folders && beside && t('fileManager.delete.beside', { n: beside }, beside),
      links && t('fileManager.delete.links', { n: links }, links),
      left.length && t('fileManager.delete.left', { n: left.length }, left.length),
      !complete && t('fileManager.delete.incomplete'),
    ]
      .filter(Boolean)
      .join(' ')
  }

  async function undoGesture(one) {
    const isAgreed = await confirm({
      title: t('fileManager.undo.title'),
      message: t(`fileManager.undo.${one.kind}`, { n: one.undoable }, one.undoable),
      confirmLabel: t('fileManager.undo.do'),
      variant: 'warn',
    })
    return isAgreed ? gestures.undo(one) : null
  }

  const tickedFolders = computed(() => lines.tickedLines.value.filter(isFolder))
  // Those whose name is known, even when they already bear it: they may not be where they belong.
  const toPutAway = computed(() =>
    lines.tickedLines.value.filter(line => names.named.value.get(line.path)?.name),
  )
  return {
    renameHere,
    moveTo,
    putAwayAt,
    extract,
    deleteThese,
    undoGesture,
    tickedFolders,
    toPutAway,
  }
}
