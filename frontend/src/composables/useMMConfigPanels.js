import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { useMediaManager } from '@/composables/useMediaManager'

/** Handlers of the CSV tab of the configuration. */
export function useMMConfigPanels() {
  const { t } = useI18n()
  const { showToast } = useToast()
  const { newNames, importRenameCsv } = useMediaManager()

  // ── CSV import/export ──
  const csvDragOver = ref(false)
  const csvPreview = ref([])

  async function dropCsv(e) {
    csvDragOver.value = false
    const f = e.dataTransfer?.files?.[0]
    if (f) await loadCsvFile(f)
  }

  async function pickCsvFile(e) {
    const f = e.target?.files?.[0]
    if (f) await loadCsvFile(f)
  }

  async function loadCsvFile(file) {
    try {
      csvPreview.value = await importRenameCsv(file)
      showToast(t('mediaManager.csvLinesLoaded', { count: csvPreview.value.length }), TOAST_TYPE.OK)
    } catch {
      showToast(t('mediaManager.csvError'), TOAST_TYPE.ERR)
    }
  }

  function applyCsvImport() {
    newNames.value = csvPreview.value.map(r => ({
      name: r.newName + (r.ext ? '.' + r.ext : ''),
      oldName: r.oldName,
      ext: r.ext || '',
      path: '',
      mismatch: false,
    }))
    csvPreview.value = []
    showToast(t('mediaManager.namesLoaded', { count: newNames.value.length }), TOAST_TYPE.OK)
  }

  function downloadCsvTemplate() {
    const rows = [
      'Old name,New name,Extension,Status',
      '"My.Movie.2024.HDRip.mkv","My Movie (2024).mkv","mkv","To rename"',
      '"Show.S01E01.VOSTFR.mp4","My Show - S01E01 - Pilot.mp4","mp4","To rename"',
    ]
    const blob = new Blob(['\ufeff' + rows.join('\n')], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'rename_template.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  return {
    csvDragOver,
    csvPreview,
    dropCsv,
    pickCsvFile,
    applyCsvImport,
    downloadCsvTemplate,
  }
}
