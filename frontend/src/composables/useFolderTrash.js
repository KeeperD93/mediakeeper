import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'

/** What the trash of the Duplicates page still holds of a media folder, to say before it is removed. */
export function useFolderTrash() {
  const { t } = useI18n()
  const { apiGet } = useApi()

  // Never fails: a trash that cannot be read says nothing.
  return async function saidOfTrash(path) {
    try {
      const { items } = await apiGet('/api/duplicates/trash')
      const count = items.filter(entry => entry.media_folder === path).length
      return count ? t('duplicates.trash.folderRemoved', { count }, count) : ''
    } catch (e) {
      console.error('[useFolderTrash.saidOfTrash]', e)
      return ''
    }
  }
}
