/** The names of this page: the settings and the writer of the new media manager, the same for every administrator. */
import { useNaming } from './file-manager/useNaming'
import { TOAST_TYPE } from '@/constants/toast'
import { mediaManagerFailureMessage } from './mediaManagerErrors'
import { apiPost, namingSettings, showToast } from './mediaManagerState'

export const { loadNaming, saveNaming } = useNaming(namingSettings)

/** The name of each of these files; ``null`` when the settings leave nothing of it. A failure is told, then thrown. */
export async function writeNames(files) {
  try {
    const { names } = await apiPost('/api/media/naming/write', { files })
    return names
  } catch (e) {
    showToast(mediaManagerFailureMessage(e), TOAST_TYPE.ERR)
    throw e
  }
}
