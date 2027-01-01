import { computed, ref, watch } from 'vue'
import {
  CHANGELOG_KIND,
  CHANGELOG_KINDS,
  CHANGELOG_SIDE,
  COUNTED_KINDS,
  TOPIC_ALL,
  TOPIC_TODO,
} from '@/constants/changelog'
import { byPage, linesOf, plainWords, topicEntries } from '@/utils/changelog'

/**
 * What is shown of one version of the changelog: a side, a topic, and a kind or a search
 * that narrow it. « To do first » and « All » always lead back to the whole.
 *
 * @param version ref of `{ admin, portal }`, the categories of each side (null: nothing there)
 * @param sides the sides this reader may see
 */
export function useChangelogBrowser(version, sides = Object.values(CHANGELOG_SIDE)) {
  const side = ref(sides[0])
  const topic = ref(TOPIC_ALL)
  const kind = ref(null)
  const search = ref('')

  const linesBySide = computed(() =>
    Object.fromEntries(sides.map(one => [one, linesOf(version.value?.[one], one)])),
  )
  const lines = computed(() => linesBySide.value[side.value])
  const todo = computed(() => lines.value.filter(line => line.kind === CHANGELOG_KIND.ACTION))
  const total = computed(() =>
    Object.values(linesBySide.value).reduce((sum, some) => sum + some.length, 0),
  )
  // Alone, a side needs no switch: nothing to choose from.
  const sideCounts = computed(() => {
    const filled = sides.filter(one => linesBySide.value[one].length)
    return filled.length > 1 ? filled.map(id => ({ id, count: linesBySide.value[id].length })) : []
  })
  const kindCounts = computed(() =>
    COUNTED_KINDS.map(id => ({ id, count: lines.value.filter(l => l.kind === id).length })).filter(
      one => one.count,
    ),
  )

  const wanted = computed(() => plainWords(search.value))
  const isSearched = computed(() => Boolean(wanted.value))
  const isNarrowed = computed(() => Boolean(kind.value) || isSearched.value)
  const kept = computed(() =>
    lines.value.filter(
      line =>
        (!kind.value || line.kind === kind.value) &&
        plainWords(`${line.page} ${line.text}`).includes(wanted.value),
    ),
  )

  const entries = computed(() => topicEntries(lines.value, side.value))
  const inTopic = (line, entry) => entry.topics.includes(line.topic)
  const topics = computed(() =>
    entries.value.map(entry => ({
      id: entry.id,
      count: kept.value.filter(line => inTopic(line, entry)).length,
    })),
  )
  const shown = computed(() => {
    const entry = entries.value.find(one => one.id === topic.value)
    return entry ? kept.value.filter(line => inTopic(line, entry)) : kept.value
  })
  const groups = computed(() =>
    CHANGELOG_KINDS.map(id => ({
      kind: id,
      lines: byPage(shown.value.filter(line => line.kind === id)),
    })).filter(group => group.lines.length),
  )

  function clearFilters() {
    kind.value = null
    search.value = ''
  }
  function start() {
    clearFilters()
    topic.value = todo.value.length ? TOPIC_TODO : TOPIC_ALL
  }
  /** What there is to do is a list of its own: a filter reads the whole instead. */
  function leaveTodo() {
    if (topic.value === TOPIC_TODO) topic.value = TOPIC_ALL
  }

  function pickSide(id) {
    side.value = id
    start()
  }
  function pickTopic(id) {
    if (id === TOPIC_TODO || id === TOPIC_ALL) clearFilters()
    topic.value = id
  }
  function toggleKind(id) {
    kind.value = kind.value === id ? null : id
    leaveTodo()
  }
  function find(text) {
    search.value = text
    leaveTodo()
  }

  watch(
    version,
    () => {
      if (!lines.value.length)
        side.value = sides.find(id => linesBySide.value[id].length) ?? sides[0]
      start()
    },
    { immediate: true },
  )

  return {
    side,
    topic,
    kind,
    search,
    todo,
    total,
    all: computed(() => lines.value.length),
    sideCounts,
    kindCounts,
    topics,
    shownCount: computed(() => shown.value.length),
    groups,
    isSearched,
    isNarrowed,
    pickSide,
    pickTopic,
    toggleKind,
    find,
  }
}
