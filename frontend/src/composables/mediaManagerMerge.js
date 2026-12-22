import { apiPost, showToast, _t } from './mediaManagerState'
import { describeContents } from './mediaManagerListing'
import { TOAST_TYPE } from '@/constants/toast'
import { useConfirm } from '@/composables/useConfirm'

const mkConfirm = useConfirm()
const NOT_AGREED = 'merge_not_agreed'
const nameOf = path => path.slice(path.lastIndexOf('/') + 1)

/**
 * Renames through ``route``. When another folder has the new name, the server
 * refuses until the user has agreed to join the two, which nothing undoes:
 * asked here. Gives the server's answer, ``null`` when the user said no.
 */
export async function renameOrAsk(route, body) {
  const url = `/api/media/${route}`
  const data = await apiPost(url, body)
  if (data.error !== NOT_AGREED) return data
  const { source_path: source, existing_path: existing } = data
  const agreed = await mkConfirm({
    title: _t('mediaManager.mergeTitle'),
    message: _t('mediaManager.mergeQuestion', { name: nameOf(existing) }),
    items: [source, existing].map(path => _t('mediaManager.folderNamed', { name: nameOf(path) })),
    detail: {
      pending: _t('mediaManager.countingFiles'),
      text: describeContents([source, existing]),
    },
    variant: 'danger',
    confirmLabel: _t('mediaManager.mergeCta'),
  })
  if (!agreed) return null
  const merged = await apiPost(url, { ...body, merge: true })
  if (merged.merged)
    showToast(_t('mediaManager.folderMerged', { name: nameOf(existing) }), TOAST_TYPE.OK, 8000)
  return merged
}
