import { computed, ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { MEDIA_SERVER_STATUS } from '@/constants/scheduler'

const ASK_EVERY_MS = 60_000

/** Whether Emby is away, and why, asked again every minute between `start` and `stop`. */
export function useEmbyOutage() {
  const { apiGet } = useApi()
  const status = ref('')
  let timer = null

  async function ask() {
    try {
      const answer = await apiGet('/api/scheduler/media-server')
      status.value = answer.away ? answer.status : ''
    } catch (err) {
      // MediaKeeper itself did not answer: nothing is known of Emby.
      console.error('[useEmbyOutage.ask]', err)
      status.value = ''
    }
  }

  function start() {
    stop()
    ask()
    timer = setInterval(ask, ASK_EVERY_MS)
  }

  function stop() {
    clearInterval(timer)
    timer = null
  }

  /** The sentence to show: its key, and the code of an error. Null while Emby works. */
  const reason = computed(() => {
    if (!status.value) return null
    if (status.value === MEDIA_SERVER_STATUS.NO_ANSWER)
      return { key: 'scheduler.embyAway.noAnswer' }
    if (MEDIA_SERVER_STATUS.KEY_REFUSED.includes(status.value))
      return { key: 'scheduler.embyAway.keyRefused' }
    return { key: 'scheduler.embyAway.error', code: status.value.replace('http_', '') }
  })

  return { reason, start, stop }
}
