import { apiPost, showToast, _t } from './mediaManagerState'
import { countContents } from './mediaManagerListing'
import { baseName } from './mediaManagerHelpers'
import { TOAST_TYPE } from '@/constants/toast'
import { useConfirm } from '@/composables/useConfirm'

const mkConfirm = useConfirm()
const NOT_AGREED = 'merge_not_agreed'

/**
 * Renames through ``route``. When another folder has the new name, the server
 * refuses until the user has agreed to join the two, which nothing undoes:
 * asked here. Gives the server's answer, ``null`` when the user said no.
 */
export async function renameOrAsk(route, body) {
  const url = `/api/media/${route}`
  const data = await apiPost(url, body)
  if (data.error !== NOT_AGREED) return data
  // Under a name that a shortcut has, the files go to the folder it opens.
  const { source_path: source, existing_path: existing, filled_path: filled } = data
  const agreed = await mkConfirm({
    title: _t('mediaManager.mergeTitle'),
    message: _t('mediaManager.mergeQuestion', { name: baseName(existing) }),
    items: [source, filled].map(path => _t('mediaManager.folderNamed', { name: baseName(path) })),
    detail: {
      pending: _t('mediaManager.countingFiles'),
      text: countContents([source, filled]).then(c => c.sentence),
    },
    variant: 'danger',
    confirmLabel: _t('mediaManager.mergeCta'),
  })
  if (!agreed) return null
  const merged = await apiPost(url, { ...body, merge: true })
  if (merged.merged)
    showToast(_t('mediaManager.folderMerged', { name: baseName(existing) }), TOAST_TYPE.OK, 8000)
  return merged
}
