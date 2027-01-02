/** The new name of each file: the one proposed, unless it was typed, moved or left alone. */
import { computed, ref, watch } from 'vue'
import { NAME_STATE, NAME_WHY, SCOPE } from '@/constants/fileManager'

export const extensionOf = name => /\.[^.\s]{1,5}$/.exec(name)?.[0] ?? ''
export const stemOf = name => name.slice(0, name.length - extensionOf(name).length)
const same = name => name.normalize('NFC').toLowerCase()
const folderOf = path => path.slice(0, path.lastIndexOf('/'))

export function useNames(folder, lines, proposing) {
  // By path: the name typed, without its extension; the files left alone.
  const typed = ref(new Map())
  const kept = ref(new Set())
  // The files whose names were put in another order, each with the path its name was proposed for.
  const given = ref(new Map())

  const proposed = computed(
    () => new Map((proposing.proposal.value?.files ?? []).map(one => [one.path, one])),
  )

  function nameOf(line) {
    const { path, name: current } = line
    const extension = extensionOf(current)
    const own = proposed.value.get(path)
    if (kept.value.has(path)) return { name: null, state: NAME_STATE.KEPT }
    if (typed.value.has(path)) {
      const stem = typed.value.get(path).trim()
      if (!stem) return { name: null, state: NAME_STATE.UNKNOWN }
      const name = stem + extension
      if (name === own?.name) return own
      return {
        ...own,
        name,
        state: name === current ? NAME_STATE.DONE : NAME_STATE.MINE,
        why: null,
      }
    }
    const from = proposed.value.get(given.value.get(path) ?? path)
    if (from?.path !== path && from?.name) {
      const name = stemOf(from.name) + extension
      return {
        ...from,
        name,
        state: name === current ? NAME_STATE.DONE : NAME_STATE.CHECK,
        why: NAME_WHY.MOVED,
      }
    }
    // Nothing looks for it any more, whatever the last answer said.
    const state = proposing.isNaming.value ? NAME_STATE.WAITING : NAME_STATE.UNKNOWN
    return own && own.state !== NAME_STATE.WAITING ? own : { ...own, name: null, state }
  }

  /** Another file no longer wants its name: what is left to say of it. */
  const alone = one =>
    proposing.proposal.value.titles[one.title]?.is_sure
      ? { state: NAME_STATE.SURE, why: null }
      : { state: NAME_STATE.CHECK, why: NAME_WHY.TITLE_UNSURE }

  /** What each file would be called, by path. Two never bear one name in one folder. */
  const named = computed(() => {
    const all = new Map(proposing.files.value.map(line => [line.path, nameOf(line)]))
    const byHand = typed.value.size || given.value.size || kept.value.size
    if (!byHand) return all
    const spots = new Map()
    for (const { path, name } of proposing.files.value) {
      const spot = `${folderOf(path)}/${same(all.get(path).name ?? name)}`
      spots.set(spot, [...(spots.get(spot) ?? []), path])
    }
    for (const paths of spots.values())
      for (const path of paths) {
        const one = all.get(path)
        if (!one.name || one.state === NAME_STATE.DONE) continue
        // The server saw the names before they were changed here.
        if (paths.length > 1)
          all.set(path, { ...one, state: NAME_STATE.CHECK, why: NAME_WHY.SAME_NAME })
        else if (one.why === NAME_WHY.SAME_NAME) all.set(path, { ...one, ...alone(one) })
      }
    return all
  })

  const isToRename = path => {
    const one = named.value.get(path)
    return Boolean(one?.name) && one.state !== NAME_STATE.DONE
  }
  const toRename = computed(() => lines.tickedLines.value.filter(line => isToRename(line.path)))
  const toCheck = computed(
    () =>
      [...named.value.values()].filter(one =>
        [NAME_STATE.CHECK, NAME_STATE.UNKNOWN].includes(one.state),
      ).length,
  )

  /** The files whose names are as they should be, or are left alone: those that may be put out of sight. */
  const settled = computed(() => {
    const isSettled = ({ state }) => [NAME_STATE.DONE, NAME_STATE.KEPT].includes(state)
    // A name being typed passes by the present one: its line stays, and the keyboard with it.
    return new Set(
      [...named.value]
        .filter(([path, one]) => isSettled(one) && !typed.value.has(path))
        .map(([path]) => path),
    )
  })

  const changed = (source, change) => {
    const next = source.value instanceof Map ? new Map(source.value) : new Set(source.value)
    change(next)
    source.value = next
  }
  /** What is being typed for a file, as it is: a space at its end may be followed by a word. */
  const typedAt = path => typed.value.get(path)
  // The files that were ticked because a name was typed for them: what is typed is meant to be given.
  const byTyping = new Set()
  function tickTyped(path) {
    const isMine = named.value.get(path)?.state === NAME_STATE.MINE
    if (isMine === byTyping.has(path) || (isMine && lines.ticked.value.has(path))) return
    lines.tickOne(path, isMine)
    if (isMine) byTyping.add(path)
    else byTyping.delete(path)
  }
  function typeName(path, stem) {
    changed(typed, all => all.set(path, stem))
    tickTyped(path)
  }
  function forgetTyped(path) {
    changed(typed, all => all.delete(path))
    tickTyped(path)
  }
  /** What was decided by hand for these files: another one may come under the name they leave. */
  const forgetNames = paths => {
    ;[typed, kept].forEach(source => changed(source, all => paths.forEach(one => all.delete(one))))
    paths.forEach(one => byTyping.delete(one))
    proposing.forgetFiles(paths)
  }
  const keepName = (path, isKept = true) =>
    changed(kept, all => (isKept ? all.add(path) : all.delete(path)))

  /** Put the name of a line on another one: those in between move by one, as in a list. */
  function moveName(fromPath, toPath) {
    const paths = lines.lines.value.filter(one => named.value.has(one.path)).map(one => one.path)
    const names = paths.map(path => given.value.get(path) ?? path)
    const [from, to] = [paths.indexOf(fromPath), paths.indexOf(toPath)]
    if (from < 0 || to < 0 || from === to) return
    names.splice(to, 0, ...names.splice(from, 1))
    given.value = new Map(paths.flatMap((path, i) => (names[i] === path ? [] : [[path, names[i]]])))
    // A name typed there was for that file.
    paths.slice(Math.min(from, to), Math.max(from, to) + 1).forEach(forgetTyped)
  }

  const isChangedByHand = computed(
    () => proposing.isChanged.value || typed.value.size + kept.value.size + given.value.size > 0,
  )
  function startOver() {
    typed.value = new Map()
    kept.value = new Set()
    given.value = new Map()
    proposing.startOver()
  }

  // What is certain is ticked by itself, and nothing else ever is.
  const tickSure = () => {
    if (folder.spot.value.scope === SCOPE.ALL) return
    lines.tickThese(
      proposing.files.value
        .filter(({ path }) => {
          const { name, state } = named.value.get(path)
          return name && (state === NAME_STATE.SURE || byTyping.has(path))
        })
        .map(one => one.path),
    )
  }
  watch(proposing.proposal, tickSure)
  watch(folder.spot, () => {
    byTyping.clear()
    typed.value = new Map()
    kept.value = new Set()
    given.value = new Map()
  })
  // Read again, the folder may hold other files of the same names.
  watch(folder.listing, () => (given.value = new Map()))

  return {
    named,
    toRename,
    toCheck,
    settled,
    typedAt,
    typeName,
    forgetTyped,
    forgetNames,
    keepName,
    moveName,
    isChangedByHand,
    startOver,
  }
}
