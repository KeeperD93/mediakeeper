import { resolveScopedError } from '@/composables/useApi'
import { NEWS_TYPE } from '@/constants/dailyDigest'

/** A date as `<input type="datetime-local">` takes it, on the clock of this device. */
function toLocalInput(value) {
  if (!value) return ''
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return ''
  const pad = n => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function toIso(value) {
  if (!value) return null
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? null : d.toISOString()
}

/** What the form opens on: a blank news item, or the one to edit. */
export function formOf(article) {
  return {
    title: article?.title || '',
    content: article?.content || '',
    type: article?.type || NEWS_TYPE.ANNOUNCEMENT,
    image_url: article?.image_url || '',
    pinned: Boolean(article?.pinned),
    reactions_enabled: article?.reactions_enabled ?? true,
    start_at: toLocalInput(article?.start_at),
    end_at: toLocalInput(article?.end_at),
  }
}

/** This screen's words for a refusal, else what the failed action was. */
export function newsRefusal(err, fallbackKey) {
  return resolveScopedError(
    'portal.admin.news.errors',
    err instanceof Error ? err.message : '',
    fallbackKey,
  )
}

/** What the form sends. */
export function payloadOf(form) {
  return {
    ...form,
    image_url: form.image_url.trim() || null,
    start_at: toIso(form.start_at),
    end_at: toIso(form.end_at),
  }
}
