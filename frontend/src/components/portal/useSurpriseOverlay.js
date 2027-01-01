import { ref, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { useTrailer } from '@/composables/portal/useTrailer'
import { useSurpriseRoll } from '@/composables/portal/useSurpriseRoll'
import { surpriseGrid } from './surpriseGrid.js'

// Each title is in one of them only: an animated film is not among the films.
export const KINDS = [
  { key: 'movie', label: 'portal.surprise.kinds.movie' },
  { key: 'animation', label: 'portal.surprise.kinds.animation' },
  { key: 'tv', label: 'portal.surprise.kinds.tv' },
  { key: 'manga', label: 'portal.surprise.kinds.manga' },
  { key: 'documentary', label: 'portal.surprise.kinds.documentary' },
]

export function useSurpriseOverlay(emit) {
  const { apiGet } = useApi()
  const { showToast } = useToast()
  const { trailer, candidates, resolve: resolveTrailer, clear: clearTrailer } = useTrailer()

  const kind = ref('movie')
  const pool = ref([])
  const loading = ref(false)
  const winner = ref(null)
  const revealed = ref(false)
  const lightboxOpen = ref(false)
  const gridWrapRef = ref(null)
  const cellSize = ref(70)
  const gap = ref(6)
  const colCount = ref(10)

  function recalcCellSize() {
    const el = gridWrapRef.value
    if (!el?.clientWidth || !el.clientHeight || !pool.value.length) return
    const grid = surpriseGrid(el.clientWidth, el.clientHeight, pool.value.length)
    cellSize.value = grid.cell
    gap.value = grid.gap
    colCount.value = grid.cols
  }

  let resizeObs = null
  watch(
    () => pool.value.length,
    () => nextTick(recalcCellSize),
  )
  watch(revealed, v => {
    if (!v) nextTick(recalcCellSize)
  })

  const { rolling, activeIdx, soundOn, toggleSound, startRoll, resetRoll } = useSurpriseRoll({
    getPool: () => pool.value,
    onReveal: idx => reveal(idx),
  })

  let turns = 0
  async function loadPool() {
    const turn = ++turns
    let items = []
    pool.value = []
    loading.value = true
    try {
      const res = await apiGet(`/api/portal/library/surprise?kind=${kind.value}&limit=50`)
      items = res?.items || []
    } catch (err) {
      console.error('[useSurpriseOverlay.loadPool]', err)
      if (turn === turns)
        showToast(resolveApiError(err.message, 'common.apiError.loadFailed'), TOAST_TYPE.ERR)
    }
    // Another tab was opened meanwhile: its own titles are on their way.
    if (turn !== turns) return
    pool.value = items
    loading.value = false
  }

  function selectKind(k) {
    if (rolling.value) return
    kind.value = k
    revealed.value = false
    winner.value = null
    resetRoll()
    clearTrailer()
    loadPool()
  }

  function launchRoll() {
    revealed.value = false
    winner.value = null
    startRoll()
  }

  function reveal(idx) {
    winner.value = pool.value[idx] || null
    revealed.value = true
    // Pre-load the trailer so the button is instant when clicked.
    if (winner.value) {
      const id = winner.value.tmdb_id || winner.value.id
      const type = winner.value.media_type || 'movie'
      resolveTrailer(type, id, winner.value.emby_item_id || null)
      localizeWinner(winner.value)
    }
  }

  // The pool comes from Emby in the library's language; re-resolve the drawn
  // pick's title + synopsis in the viewer's language from TMDB (no-op without a
  // tmdb_id, keeps the Emby values on any failure).
  async function localizeWinner(item) {
    if (!item.tmdb_id) return
    try {
      const res = await apiGet(
        `/api/portal/library/localized-meta?tmdb_id=${item.tmdb_id}&media_type=${item.media_type}`,
      )
      if (winner.value === item && res) {
        winner.value = {
          ...item,
          title: res.title || item.title,
          overview: res.overview || item.overview,
        }
      }
    } catch {
      /* keep the Emby title/overview */
    }
  }

  function retry() {
    revealed.value = false
    winner.value = null
    clearTrailer()
    setTimeout(() => startRoll(), 250)
  }

  function openTrailer() {
    if (trailer.value) lightboxOpen.value = true
  }

  function formatRuntime(min) {
    if (!min) return ''
    const h = Math.floor(min / 60)
    const m = min % 60
    return h > 0 ? `${h}h${m > 0 ? String(m).padStart(2, '0') : ''}` : `${m}min`
  }

  function close() {
    resetRoll()
    clearTrailer()
    emit('close')
  }

  onMounted(() => {
    loadPool()
    document.body.style.overflow = 'hidden'
    nextTick(() => {
      recalcCellSize()
      if (gridWrapRef.value) {
        resizeObs = new ResizeObserver(recalcCellSize)
        resizeObs.observe(gridWrapRef.value)
      }
    })
  })

  onBeforeUnmount(() => {
    document.body.style.overflow = ''
    resizeObs?.disconnect()
  })

  return {
    KINDS,
    kind,
    pool,
    loading,
    winner,
    revealed,
    lightboxOpen,
    gridWrapRef,
    cellSize,
    gap,
    colCount,
    rolling,
    activeIdx,
    soundOn,
    trailers: candidates,
    toggleSound,
    selectKind,
    launchRoll,
    retry,
    openTrailer,
    formatRuntime,
    close,
  }
}
