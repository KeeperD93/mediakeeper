import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { TRAILER_SOURCE, YOUTUBE_EMBED_ORIGIN } from '@/constants/trailers'
import { safeIframeSrc } from '@/utils/safeUrl'

const EMBED_OPTIONS = 'autoplay=1&controls=1&rel=0&modestbranding=1&playsinline=1'
// What the embed of YouTube tells, once asked to.
const REFUSED = 'onError'
const CHANGED = 'onStateChange'
const ASKED_WITH = { id: 1, channel: 'widget' }
// Without news of the video, as when an extension of the browser keeps the embed silent, it shows as it is.
const CURTAIN_MS = 2500

// Gone, or blocked for the country: not offered again until the page is loaded anew.
const refused = reactive(new Set())

function readNews(data) {
  try {
    return JSON.parse(data) ?? {}
  } catch {
    return {}
  }
}

/**
 * Plays the best of `trailers` that can be: one that YouTube refuses gives way to the next by
 * itself, and `onNone` is called when none is left. `frame` is the iframe that shows it.
 */
export function useTrailerPlayer(trailers, frame, onNone) {
  const playable = computed(() => trailers.value.filter(one => !refused.has(one.url)))
  const index = ref(0)
  const current = computed(() => playable.value[index.value % playable.value.length] ?? null)
  const hasAlternatives = computed(() => playable.value.length > 1)

  const isYouTube = computed(() => current.value?.source === TRAILER_SOURCE.YOUTUBE)
  // Only a validated https address (defence in depth: the server already builds fixed ones). Without
  // it, no iframe.
  const iframeSrc = computed(() => {
    if (!current.value || current.value.source === TRAILER_SOURCE.EMBY) return null
    const address = safeIframeSrc(current.value.url)
    if (!address) return null
    const news = isYouTube.value
      ? `&enablejsapi=1&origin=${encodeURIComponent(window.location.origin)}`
      : ''
    return `${address}?${EMBED_OPTIONS}${news}`
  })

  // Down until the video plays: what YouTube says when it refuses one is not for the viewer.
  const isWaiting = ref(false)
  let curtain = 0
  watch(
    iframeSrc,
    src => {
      clearTimeout(curtain)
      isWaiting.value = Boolean(src) && isYouTube.value
      if (isWaiting.value) curtain = setTimeout(() => (isWaiting.value = false), CURTAIN_MS)
    },
    { immediate: true },
  )

  function cycle() {
    index.value = (index.value + 1) % playable.value.length
  }

  function giveWay() {
    if (!current.value) return
    refused.add(current.value.url)
    if (!playable.value.length) onNone()
  }

  /** Once loaded, the embed only speaks to a page that asked for it. */
  function askForNews() {
    if (!isYouTube.value) return
    const ask = said =>
      frame.value.contentWindow.postMessage(
        JSON.stringify({ ...said, ...ASKED_WITH }),
        YOUTUBE_EMBED_ORIGIN,
      )
    ask({ event: 'listening' })
    for (const news of [REFUSED, CHANGED])
      ask({ event: 'command', func: 'addEventListener', args: [news] })
  }

  function onMessage({ origin, source, data }) {
    if (origin !== YOUTUBE_EMBED_ORIGIN || source !== frame.value?.contentWindow) return
    const { event } = readNews(data)
    if (event === REFUSED) giveWay()
    else if (event === CHANGED) isWaiting.value = false
  }

  onMounted(() => {
    window.addEventListener('message', onMessage)
    if (!current.value) onNone()
  })
  onBeforeUnmount(() => {
    window.removeEventListener('message', onMessage)
    clearTimeout(curtain)
  })

  return { current, iframeSrc, isWaiting, hasAlternatives, cycle, giveWay, askForNews }
}
