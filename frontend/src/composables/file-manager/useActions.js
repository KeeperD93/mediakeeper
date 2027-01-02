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
import { GESTURE, GESTURE_STATUS, LINE_OVER } from '@/constants/fileManager'
import { FILE_TYPE } from '@/constants/mediaManager'
import { TOAST_TYPE } from '@/constants/toast'
import { stemOf } from './useNames'

const GOES_WITH_RE = /\.(?:srt|ass|ssa|vtt|sub|idx|nfo|jpe?g|png|webp|tbn|gif|bmp)$/i
const SUBTITLE_RE = /\.(?:srt|ass|ssa|vtt|sub|idx|sup)$/i
const isFolder = line => line.type === FILE_TYPE.FOLDER
/** The file as it is shown: another one that took its place since is left alone. */
const seenOf = line => (isFolder(line) ? {} : { seen: { size: line.size, mtime: line.mtime } })

/** ``shared``: the gestures, and what was cut, the same for every list of the page. */
export function useActions(folder, lines, names, shared) {
  const { apiGet, apiPost } = useApi()
  const { showToast } = useToast()
  const { t } = useI18n()
  const confirm = useConfirm()

  const fail = (where, e) => {
    console.error(`[useActions.${where}]`, e)
    showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR)
  }

  /** The ticked files that would change name, each with the name it shows. */
  const renameHere = () =>
    shared.run(
      GESTURE.RENAME,
      names.toRename.value.map(line => ({
        path: line.path,
        name: names.named.value.get(line.path).name,
        ...seenOf(line),
      })),
    )

  /** Give a folder another name. The one that is open stays open under it. */
  async function renameFolder(line, name) {
    const isOpen = line.path === folder.listing.value.here
    const { place, path } = folder.spot.value
    // The list is read again under the former name meanwhile, which is no longer there.
    folder.keepOpen(isOpen)
    try {
      const told = await shared.run(GESTURE.RENAME, [{ path: line.path, name }])
      if (!isOpen || told?.status !== GESTURE_STATUS.DONE) return
      // Its name as it was written: some signs are refused by the disks.
      const [{ after }] = await shared.readLines(told)
      const above = path.split('/').slice(0, -1)
      folder.openFolder(place.key, [...above, after.split('/').at(-1)].join('/'))
    } finally {
      folder.keepOpen(false)
    }
  }

  /** Make a folder in the one that is open. */
  async function createFolder(name) {
    try {
      const { error, results = [] } = await apiPost('/api/media/create-folders', {
        folders: [{ parent_path: folder.listing.value.here, folder_name: name }],
      })
      const refusal = error ?? results[0]?.error
      if (refusal) showToast(mediaManagerErrorMessage(refusal), TOAST_TYPE.ERR)
      folder.reload()
    } catch (e) {
      fail('createFolder', e)
    }
  }

  /** Put these files and folders in another folder, with their new names when asked to. */
  const moveTo = (target, some = lines.tickedLines.value, { withNames = false } = {}) =>
    shared.run(
      GESTURE.MOVE,
      some.map(line => ({
        path: line.path,
        folder: target,
        ...(withNames && { name: names.named.value.get(line.path)?.name ?? line.name }),
        ...seenOf(line),
      })),
    )

  /** Move here what was cut, or in this folder. What could not even be asked stays cut. */
  async function paste(target = folder.listing.value.here) {
    const some = shared.cut.value
    if (!target || !some.length) return
    if (await moveTo(target, some)) shared.uncut()
  }

  /** The files held by the mouse are let go on this folder. */
  function dropIn(event, target) {
    const some = shared.takeFiles(event, target)
    if (some) moveTo(target, some)
  }

  /** Put each file in the folder found for it, under its new name. */
  const putAwayAt = homes =>
    shared.run(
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
    if (shared.isRefused()) return null
    const { here, place, path } = { here: folder.listing.value.here, ...folder.spot.value }
    const query = new URLSearchParams({ path })
    some.forEach(line => query.append('open', line.name))
    try {
      const found = await apiGet(`/api/media/folder/${place.key}?${query}`)
      if (found.error) return showToast(mediaManagerErrorMessage(found.error), TOAST_TYPE.ERR)
      if (!found.items.length) return showToast(t('fileManager.extract.nothing'), TOAST_TYPE.WARN)
      // The subtitles and the pictures that bear the name of one of these files go with it.
      const stems = found.items.map(one => stemOf(one.name))
      const stays =
        found.others.filter(
          one => !GOES_WITH_RE.test(one.name) || !stems.some(stem => one.name.startsWith(stem)),
        ).length + found.unnamed
      const isAgreed = await confirm({
        title: t('fileManager.extract.title', { n: found.items.length }, found.items.length),
        message: stays
          ? t('fileManager.extract.stays', { n: stays }, stays)
          : t('fileManager.extract.message'),
        items: found.items.map(line => `${line.folder}/${line.name}`),
        confirmLabel: t('fileManager.extract.do'),
      })
      if (!isAgreed) return null
      return shared.run(
        GESTURE.EXTRACT,
        found.items.map(line => ({ path: line.path, folder: here, ...seenOf(line) })),
      )
    } catch (e) {
      return fail('extract', e)
    }
  }

  /**
   * Ask before files leave: for the trash, unless it is off or the box under the question says otherwise.
   * ``inTrash`` and ``forGood``: what each says. Resolves to the gesture agreed to, ``null`` when none was.
   */
  async function askFirst({ inTrash, forGood, ...both }) {
    const trash = await shared.readTrash()
    if (!trash) return null
    const { on, days } = trash
    const option = on && {
      label: t('duplicates.trash.rightAway'),
      checked: false,
      ticked: { ...forGood, confirmLabel: t('common.delete') },
    }
    const promise = on && t('duplicates.trash.promise', { days }, days)
    const isAgreed = await confirm({
      ...both,
      ...(on
        ? {
            ...inTrash,
            message: [inTrash.message, promise].filter(Boolean).join(' '),
            confirmLabel: t('duplicates.trash.confirm'),
            option,
          }
        : { ...forGood, confirmLabel: t('common.delete') }),
      variant: 'danger',
    })
    if (!isAgreed) return null
    return on && !option.checked ? GESTURE.TRASH : GESTURE.DELETE
  }

  /** The key: only what somebody ticked, never what the page did by itself as the folder opened. */
  function deleteTicked() {
    if (lines.wasTicked.value || !lines.tickedLines.value.length) return deleteThese()
    if (!shared.isRefused()) showToast(t('fileManager.delete.tickFirst'), TOAST_TYPE.INFO)
    return null
  }

  async function deleteThese(some = lines.tickedLines.value) {
    if (!some.length || shared.isRefused()) return null
    const paths = some.map(line => line.path)
    let counted
    const count = shared.countGoing(paths).then(
      found => {
        counted = found
        return sentenceOf(found)
      },
      e => {
        console.error('[useActions.deleteThese]', e)
        return t('fileManager.delete.notCounted')
      },
    )
    const kind = await askFirst({
      inTrash: { title: t('fileManager.delete.trash', { n: some.length }, some.length) },
      forGood: {
        title: t('fileManager.delete.title', { n: some.length }, some.length),
        message: t('fileManager.delete.message'),
      },
      items: some.map(line => line.name),
      detail: { pending: t('fileManager.delete.counting'), text: count },
    })
    if (!kind) return null
    return shared.run(
      kind,
      some.map(line => ({ path: line.path, ...seenOf(line) })),
      counted ? { expected_files: counted.files } : {},
    )
  }

  /** Delete the folders the last gesture emptied, once the person has read what is still in them. */
  async function deleteEmptied() {
    const some = shared.emptied.value
    const nLeft = some.reduce((sum, one) => sum + one.left.length, 0)
    const title = t('fileManager.emptied.title', { n: some.length }, some.length)
    // Nobody could tell which video they are of: somebody may want them, and a list of files does not say it.
    const nSubtitles = some.flatMap(one => one.left).filter(name => SUBTITLE_RE.test(name)).length
    const saying = key => ({
      title,
      message: [
        nLeft
          ? t(`fileManager.emptied.${key}`, { n: nLeft }, nLeft)
          : t('fileManager.emptied.nothing'),
        nSubtitles && t('fileManager.emptied.subtitles', { n: nSubtitles }, nSubtitles),
      ]
        .filter(Boolean)
        .join(' '),
    })
    const kind = await askFirst({
      inTrash: saying('left'),
      forGood: saying('leftForGood'),
      // With the folder it is in: "Season 1" alone says nothing.
      items: some.map(({ path, left }) =>
        [path.split('/').slice(-2).join(' › '), ...left].join(' · '),
      ),
    })
    if (!kind) return null
    const lines = some.map(({ path, left }) => ({ path, left }))
    return shared.run(kind, lines, { expected_files: nLeft })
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
    const done = (await shared.readLines(one)).filter(
      line => LINE_OVER.includes(line.result) && !line.is_undone,
    )
    const lost = done.flatMap(line => line.lost).length
    const replaced = done.flatMap(line => line.replaced).length
    const isDeletion = one.kind === GESTURE.TRASH
    const back = isDeletion ? one.undoable - lost : one.undoable
    const kept = isDeletion ? 0 : replaced - lost
    const isAgreed = await confirm({
      title: t('fileManager.undo.title'),
      message: [
        back && t(`fileManager.undo.${one.kind}`, { n: back }, back),
        kept && t('fileManager.undo.kept', { n: kept }, kept),
        lost && t(`fileManager.undo.${isDeletion ? 'gone' : 'lost'}`, { n: lost }, lost),
      ]
        .filter(Boolean)
        .join(' '),
      confirmLabel: t('fileManager.undo.do'),
      variant: 'warn',
    })
    return isAgreed ? shared.undo(one) : null
  }

  const tickedFolders = computed(() => lines.tickedLines.value.filter(isFolder))
  // Those whose name is known, even when they already bear it: they may not be where they belong.
  const toPutAway = computed(() =>
    lines.tickedLines.value.filter(line => names.named.value.get(line.path)?.name),
  )
  return {
    renameHere,
    renameFolder,
    createFolder,
    moveTo,
    paste,
    dropIn,
    putAwayAt,
    extract,
    deleteThese,
    deleteTicked,
    deleteEmptied,
    undoGesture,
    tickedFolders,
    toPutAway,
  }
}
