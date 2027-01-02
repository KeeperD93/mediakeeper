import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'

/** What the trash of the Duplicates page still holds of a media folder, to say before it is removed. */
export function useFolderTrash() {
  const { t } = useI18n()
  const { apiGet } = useApi()

  // Never fails: of a trash that cannot be read, that is what is said.
  return async function saidOfTrash(path) {
    const isHere = ({ media_folder }) => media_folder === path
    try {
      const { items, silent } = await apiGet('/api/duplicates/trash')
      if (silent.some(isHere)) return t('duplicates.trash.folderUnread')
      const count = items.filter(isHere).length
      return count ? t('duplicates.trash.folderRemoved', { count }, count) : ''
    } catch (e) {
      console.error('[useFolderTrash.saidOfTrash]', e)
      return t('duplicates.trash.folderUnread')
    }
  }
}
