<template>
  <div class="cinema-wl mk-page-root" :class="{ 'wl-fill': activeTab === 'timeline' }">
    <!-- Mesh background identical to Dashboard/Stats -->

    <div class="wl-inner">
      <div v-if="(loading || !opened) && !data" class="wl-center">
        <MkSpinner size="md" />
      </div>

      <div v-else-if="!data || (!data.scan_time && !data.series?.length)" class="wl-center">
        <ClipboardCheck class="wl-empty-icon" :size="48" :stroke-width="1.5" />
        <p class="wl-empty-text">{{ $t('watchlist.noScan') }}</p>
        <button class="wl-scan-btn" :disabled="loading" @click="refreshScan">
          <RefreshCw :size="14" />
          {{ $t('watchlist.startScan') }}
        </button>
      </div>

      <template v-else>
        <div v-show="activeTab === 'missing'" class="tab-panel">
          <WlSeriesView type="missing" @scan="refreshScan" />
        </div>
        <div v-if="mounted.timeline" v-show="activeTab === 'timeline'" class="tab-panel">
          <WlTimelineView />
        </div>
        <div v-show="activeTab === 'suivi'" class="tab-panel"><WlSuiviView /></div>
        <div v-if="mounted.calendar" v-show="activeTab === 'calendar'" class="tab-panel">
          <WlCalendarView />
        </div>
        <div v-show="activeTab === 'ignored'" class="tab-panel"><WlIgnoredView /></div>
      </template>
    </div>
  </div>
</template>

<script setup>
defineOptions({ name: 'WatchlistView' })
import { reactive, ref, watch, onMounted, defineAsyncComponent } from 'vue'
import { useI18n } from 'vue-i18n'
import { useWatchlist } from '@/composables/useWatchlist'
import { useTabSync } from '@/composables/useTabSync'
import { SIDEBAR_SUB_TABS } from '@/constants/sidebarSubTabs'
const WlSeriesView = defineAsyncComponent(() => import('@/components/watchlist/WlSeriesView.vue'))
const WlTimelineView = defineAsyncComponent(
  () => import('@/components/watchlist/WlTimelineView.vue'),
)
const WlSuiviView = defineAsyncComponent(() => import('@/components/watchlist/WlSuiviView.vue'))
const WlCalendarView = defineAsyncComponent(
  () => import('@/components/watchlist/WlCalendarView.vue'),
)
const WlIgnoredView = defineAsyncComponent(() => import('@/components/watchlist/WlIgnoredView.vue'))
import { ClipboardCheck, RefreshCw } from 'lucide-vue-next'
import MkSpinner from '@/components/common/MkSpinner.vue'

const {
  data,
  loading,
  loadIgnored,
  loadTracked,
  loadScan,
  refreshScan,
  prefetchCalendar,
  reloadForLocale,
} = useWatchlist()
const { locale } = useI18n()
const TAB_IDS = SIDEBAR_SUB_TABS['/watchlist'].map(t => t.id)
const activeTab = useTabSync(TAB_IDS, TAB_IDS[0])

// Lazy mount: only mount heavy tabs on first selection
const mounted = reactive({ timeline: false, calendar: false })
watch(
  activeTab,
  tab => {
    if (tab === 'timeline') mounted.timeline = true
    if (tab === 'calendar') mounted.calendar = true
  },
  { immediate: true },
)

// Re-localize watchlist content when the viewer's language changes (the backend
// resolves display fields per request from the X-MK-Locale header).
watch(locale, reloadForLocale)

// Nothing is said of the scan before it was asked for: what is ignored comes first.
const opened = ref(false)
onMounted(async () => {
  await Promise.all([loadIgnored(), loadTracked()])
  loadScan()
  opened.value = true
  prefetchCalendar() // populates calCache + timelineItems in the background
})
</script>

<style scoped>
.cinema-wl {
  position: relative;
  min-height: 100%;
  padding: 12px 24px 24px;
  /* `clip` instead of `hidden`: `hidden` would have turned the root into a
     scroll container and blocked vertical document scroll. `clip` clips
     horizontal overflow without creating a scroll context. */
  overflow-x: clip;
}
.wl-inner {
  position: relative;
  z-index: 1;
}
.tab-panel {
  animation: tab-in 0.25s ease;
}
@keyframes tab-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
/* Timeline tab (desktop): make the active panel fill the scrollable content
   area so the timeline's own panel isn't capped at 80vh — that cap left an
   empty band below it on tall screens. Mobile keeps a single page scroll. */
@media (min-width: 768px) {
  .wl-fill {
    display: flex;
    flex-direction: column;
    height: 100%;
  }
  .wl-fill .wl-inner {
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }
  .wl-fill .tab-panel {
    flex: 1;
    min-height: 0;
  }
}
.wl-center {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 80px 24px;
  gap: 16px;
}
.wl-scan-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 10px 20px;
  border-radius: var(--radius-card);
  background: var(--accent-600);
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-weight: var(--font-medium);
  border: none;
  cursor: pointer;
  font-family: inherit;
}
.wl-empty-icon {
  opacity: 0.2;
  color: var(--text-muted);
}
.wl-empty-text {
  color: var(--text-muted);
  font-size: var(--text-sm);
}
@media (max-width: 767px) {
  .cinema-wl {
    padding: 0 16px 16px;
  }
}
</style>
