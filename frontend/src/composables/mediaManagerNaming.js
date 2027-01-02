/** The names of this page: the settings and the writer of the new media manager, the same for every administrator. */
import { useNaming } from './file-manager/useNaming'
import { apiPost, namingSettings } from './mediaManagerState'

export const { loadNaming, saveNaming } = useNaming(namingSettings)

/** The name of each of these files; ``null`` when the settings leave nothing of it. */
export async function writeNames(files) {
  const { names } = await apiPost('/api/media/naming/write', { files })
  return names
}
