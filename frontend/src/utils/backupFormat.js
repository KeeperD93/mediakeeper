import { localizedDateTime } from '@/utils/datetime'

export function formatBackupDate(iso) {
  return localizedDateTime(new Date(iso), {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
