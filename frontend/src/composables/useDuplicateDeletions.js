import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveApiError, resolveScopedError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { formatBytes } from '@/utils/bytes'
import {
  copySets,
  getRuleDeletions,
  languageNames,
  languagesLost,
  tellApart,
} from '@/utils/duplicates'

// Files per request, so that each one is answered before a proxy gives up on it.
const DELETE_CHUNK = 10
const NOT_FOUND = 'not_found'
// What a refusal says once known who asked: to keep another version only helps whoever wants the file gone.
const SAID_FOR = {
  unwanted: { same_file: 'same_file_unwanted' },
  // A rule asks for every version it keeps, a deletion by hand for one.
  rules: { no_other_copy: 'kept_not_verified', copy_not_verified: 'kept_not_verified' },
}

/** What deletes files on the Duplicates page: the rules, and the buttons of a title. */
export function useDuplicateDeletions({
  duplicates,
  activeDuplicates,
  ignoredRead,
  rules,
  historyStats,
  readDuplicates,
  loadHistory,
  loadHistoryStats,
}) {
  const { t, locale } = useI18n()
  const { apiPost } = useApi()
  const { showToast } = useToast()
  const mkConfirm = useConfirm()

  const deleting = ref(false)

  const rulesTargets = computed(() =>
    ignoredRead.value
      ? activeDuplicates.value.flatMap(item => getRuleDeletions(item, rules.value))
      : [],
  )
  const rulesMatchCount = computed(() => rulesTargets.value.length)
  async function applyRules() {
    // The files counted in the question, whatever the list becomes meanwhile.
    const targets = rulesTargets.value
    if (!targets.length) return
    const count = targets.length
    const size = formatBytes(targets.reduce((sum, { src }) => sum + (src.size_bytes || 0), 0))
    const confirmed = await mkConfirm({
      title: t('common.confirmTitle.delete'),
      message: t('duplicates.applyRulesConfirm', { count, size }, count),
      items: targets.map(({ src, kept }) => tellApart([src, ...kept].map(s => s.path))[0]),
      variant: 'danger',
      confirmLabel: t('common.delete'),
    })
    if (!confirmed) return
    const deleted = await deleteCopies(targets, { by: 'rules' })
    if (deleted)
      showToast(t('duplicates.filesDeletedByRules', { count: deleted }, deleted), TOAST_TYPE.OK)
  }

  const shown = src => ({
    path: src.path,
    size_bytes: src.size_bytes || 0,
    duration_s: src.duration_s || 0,
    audio: src.audio,
  })
  /**
   * Delete copies, each with the versions the user was told would stay: the
   * server checks one of them on the disk first. ``told``: what the user was warned
   * of, refused otherwise. Resolves to the number deleted.
   */
  async function deleteCopies(targets, told = {}) {
    let deleted = 0
    let gone = 0
    const failures = new Map()
    deleting.value = true
    for (let i = 0; i < targets.length; i += DELETE_CHUNK) {
      const chunk = targets.slice(i, i + DELETE_CHUNK)
      try {
        const { results } = await apiPost('/api/duplicates/delete', {
          copies: chunk.map(({ src, kept }) => ({
            ...shown(src),
            kept: kept.map(shown),
            despite_difference: !!told.differs,
            despite_languages: told.lost ?? [],
            every_kept: told.by === 'rules',
          })),
        })
        const done = chunk.filter((_, n) => !results[n].error)
        deleted += done.length
        chunk.forEach((copy, n) => {
          const { error } = results[n]
          // It went with another path to the same film, or it was moved or unplugged since: only its
          // absence is sure.
          if (error === NOT_FOUND) {
            unlist(copy)
            gone++
          } else if (error) failures.set(error, (failures.get(error) || 0) + 1)
        })
        await forgetCopies(done)
      } catch (e) {
        await afterNoAnswer(e)
        break
      }
    }
    deleting.value = false
    if (deleted) await loadHistory()
    for (const [code, count] of failures) {
      const said = SAID_FOR[told.by]?.[code] ?? code
      const reason = resolveScopedError('duplicates.errors', said, 'duplicates.errors.failed')
      showToast(t('duplicates.notDeleted', { count, reason }, count), TOAST_TYPE.ERR)
    }
    if (gone) showToast(t('duplicates.gone', { count: gone }, gone), TOAST_TYPE.INFO)
    return deleted
  }
  // The server may have deleted some, and go on: only the list can tell.
  async function afterNoAnswer(error) {
    console.error('[useDuplicateDeletions.deleteCopies]', error)
    showToast(resolveApiError(error.message, 'duplicates.noAnswer'), TOAST_TYPE.WARN)
    try {
      await readDuplicates(true)
      await Promise.all([loadHistory(), loadHistoryStats()])
    } catch (e) {
      console.error('[useDuplicateDeletions.afterNoAnswer]', e)
    }
  }
  function unlist({ src }) {
    // A file may be listed under several titles.
    for (const item of duplicates.value.filter(d => d.sources.some(s => s.path === src.path))) {
      item.sources = item.sources.filter(s => s.path !== src.path)
      if (item.copies) item.copies--
      if (copySets(item).length < 2) item.differs_by = null
    }
    duplicates.value = duplicates.value.filter(d => d.sources.length > 1)
  }
  async function forgetCopies(copies) {
    if (!copies.length) return
    for (const copy of copies) {
      unlist(copy)
      historyStats.value.total_deleted++
      historyStats.value.total_bytes_freed += copy.src.size_bytes || 0
    }
    try {
      await apiPost('/api/duplicates/history/add', {
        entries: copies.map(({ item, src }) => ({
          title: item.title,
          filename: src.name,
          size_bytes: src.size_bytes || 0,
          action: 'deleted',
        })),
      })
    } catch {
      /* silent: history tracking is best-effort */
    }
  }
  // A deletion by hand may go against the limits of the rules, once told so.
  function warningFor(item, targets) {
    const differs = targets.some(({ src, kept }) => kept.every(s => s.version !== src.version))
    const lost = languagesLost(
      targets.map(({ src }) => src),
      targets.flatMap(({ kept }) => kept),
    )
    const languages = languageNames(lost, locale.value, t('duplicates.unknownLanguage')).join(', ')
    const warnings = [
      differs && t(`duplicates.differs.${item.differs_by}`),
      lost.length && t('duplicates.languagesLost', { languages }, lost.length),
      targets.some(({ src }) => src.shared) && t('duplicates.sharedWarning'),
    ].filter(Boolean)
    return {
      told: { differs, lost },
      warning: warnings.map(w => ` ${w}`).join(''),
    }
  }
  async function deleteSource(item, src) {
    const others = item.sources.filter(s => s.path !== src.path)
    // Another programme only vouches, once told so, where there is no copy of this one.
    const same = others.filter(s => s.version === src.version)
    const targets = [{ item, src, kept: same.length ? same : others }]
    const { told, warning } = warningFor(item, targets)
    const confirmed = await mkConfirm({
      title: t('common.confirmTitle.delete'),
      message: t('duplicates.deleteOneConfirm') + warning,
      items: [src.path],
      variant: 'danger',
      confirmLabel: t('common.delete'),
    })
    if (!confirmed) return
    const by = others.length > 1 ? 'unwanted' : undefined
    if (await deleteCopies(targets, { ...told, by }))
      showToast(t('duplicates.fileDeleted'), TOAST_TYPE.OK)
  }
  async function keepSource(item, keepSrc) {
    const targets = item.sources
      .filter(s => s.path !== keepSrc.path)
      .map(src => ({ item, src, kept: [keepSrc] }))
    if (!targets.length) return
    const { told, warning } = warningFor(item, targets)
    const n = targets.length
    const files = [keepSrc, ...targets.map(({ src }) => src)]
    const ends = tellApart(files.map(src => src.path))
    // Two copies may differ by their quality alone.
    const named = (src, i) =>
      [ends[i], src.resolution, src.size_bytes && formatBytes(src.size_bytes)]
        .filter(Boolean)
        .join(' · ')
    const confirmed = await mkConfirm({
      title: t('common.confirmTitle.keepOne'),
      message: t('duplicates.keepConfirm', { n }, n) + warning,
      items: files.map((src, i) =>
        t(i ? 'duplicates.fileGoes' : 'duplicates.fileStays', { file: named(src, i) }),
      ),
      variant: 'danger',
      confirmLabel: t('duplicates.deleteVersions', { n }, n),
    })
    if (!confirmed) return
    const deleted = await deleteCopies(targets, told)
    if (deleted) showToast(t('duplicates.cleaned', { n: deleted }, deleted), TOAST_TYPE.OK)
  }

  return { deleting, rulesMatchCount, applyRules, deleteSource, keepSource }
}
