/** What files hold, in a few words, to choose between two of them: read by the server, one after the other. */
import { onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { mediaManagerErrorMessage } from '@/composables/mediaManagerErrors'
import { formatDuration, hdrLabel, languageLabel } from '@/utils/mediaMeta'

export function useQuality() {
  const { apiGet } = useApi()
  const { t } = useI18n()
  // By path: what is said of each, empty until it is read. None: it could not be.
  const quality = ref(new Map())
  let isOver = false
  onUnmounted(() => (isOver = true))

  function say({
    video_tracks: [picture] = [],
    audio_tracks: sounds = [],
    duration_seconds: long,
  }) {
    const spoken = sounds.filter(one => !one.is_commentary && one.language_code)
    const languages = new Set(spoken.map(one => languageLabel(one.language_code, t)))
    return [
      picture?.resolution,
      picture?.codec,
      picture?.hdr_type && hdrLabel(picture.hdr_type),
      [...languages].join(', '),
      formatDuration(long),
    ]
      .filter(Boolean)
      .join(' · ')
  }

  async function read(path) {
    try {
      const found = await apiGet(`/api/media/metadata?path=${encodeURIComponent(path)}`)
      quality.value.set(path, found.error ? mediaManagerErrorMessage(found.error) : say(found))
    } catch (e) {
      // The size and the date are still there to choose by.
      console.warn('[useQuality.read]', e)
      quality.value.delete(path)
    }
  }
  /** As long as somebody looks at them. */
  async function readQuality(paths) {
    const asked = paths.filter(path => !quality.value.has(path))
    asked.forEach(path => quality.value.set(path, ''))
    for (const path of asked) {
      if (isOver) return
      await read(path)
    }
  }

  return { quality, readQuality }
}
