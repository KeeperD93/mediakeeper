import { computed, ref, onMounted, onUnmounted } from 'vue'
import { useApi } from '@/composables/useApi'
import { localizedDateTime } from '@/utils/datetime'
import { FEEDBACK_STATUS } from '@/constants/feedback'
import { TOPBAR_ALERT } from '@/constants/topbarAlerts'

const MAX_LINES = 10
const ADULT_MARKS_ID = 'adult_marks_'

const newestFirst = (a, b) => new Date(b.date || 0) - new Date(a.date || 0)

export function useTopbarAlerts() {
  const { apiGet, apiPost, apiDelete } = useApi()
  const alertCount = ref(0)
  const recentAlerts = ref([])
  const seenIds = ref(new Set())
  let alertTimer = null

  async function loadAlertCount() {
    try {
      const [alerts, seen, chatData, feedbackData, adultMarks, setup] = await Promise.all([
        apiGet('/api/emby/alerts').catch(() => null),
        apiGet('/api/alerts/seen').catch(() => null),
        apiGet('/api/portal/admin/requests/chat/reports?only_open=true').catch(() => null),
        apiGet(`/api/feedback/reports?status=${FEEDBACK_STATUS.PENDING}`).catch(() => null),
        apiGet('/api/portal/admin/adult-marks/pending').catch(() => null),
        apiGet('/api/system/missing-setup').catch(() => null),
      ])
      // Sources are independent: render whatever succeeded this tick instead of
      // blanking the panel when one fetch fails. Only bail when every data
      // source failed (transient blip) so the last panel stays put.
      if (!alerts && !chatData && !feedbackData && !adultMarks && !setup) return
      if (seen) seenIds.value = new Set((seen.seen || []).map(String))

      const embyItems = (Array.isArray(alerts) ? alerts : []).slice(0, 10).map(a => ({
        kind: TOPBAR_ALERT.EMBY,
        id: a.id || a.date,
        name: a.name,
        date: a.date,
        raw: a,
      }))

      const chatItems = ((chatData && chatData.items) || []).map(r => ({
        kind: TOPBAR_ALERT.CHAT_REPORT,
        id: `chat_report_${r.id}`,
        // Excerpt only: AppTopbar wraps it in the translated label, so a
        // language switch applies at once.
        name: (r.message_content || '').slice(0, 80),
        date: r.created_at,
        report_id: r.id,
        message_id: r.message_id,
        message_deleted: r.message_deleted,
        author_name: r.message_author_name,
      }))

      const feedbackItems = ((feedbackData && feedbackData.items) || []).map(r => ({
        kind: TOPBAR_ALERT.FEEDBACK_PENDING,
        id: `feedback_${r.id}`,
        name: r.title,
        date: r.created_at,
        report_id: r.id,
      }))

      // One line for all of them, named after the newest title.
      const adultMarkItems = adultMarks?.count
        ? [
            {
              kind: TOPBAR_ALERT.ADULT_MARKS_PENDING,
              id: `${ADULT_MARKS_ID}${adultMarks.latest_id}`,
              latest_id: adultMarks.latest_id,
              count: adultMarks.count,
              date: adultMarks.latest_at,
            },
          ]
        : []

      // On top as long as it lasts: the portal waits for it.
      const setupItems = (setup?.missing || []).map(name => ({
        kind: TOPBAR_ALERT.SETUP_MISSING,
        id: `setup_${name}`,
        step: name,
      }))

      // Its place is kept: it speaks for every title, however old the newest is.
      const others = [...chatItems, ...feedbackItems, ...embyItems]
        .sort(newestFirst)
        .slice(0, MAX_LINES - adultMarkItems.length - setupItems.length)
      recentAlerts.value = [...setupItems, ...[...others, ...adultMarkItems].sort(newestFirst)]
      alertCount.value = recentAlerts.value.filter(a => !isAlertSeen(a)).length
    } catch {
      /* silent: topbar alerts poll, retries on next tick */
    }
  }

  async function dismissChatReport(alert) {
    await apiPost(`/api/portal/admin/requests/chat/reports/${alert.report_id}/dismiss`, {}).catch(
      () => null,
    )
    await loadAlertCount()
  }

  async function deleteChatMessage(alert) {
    await apiDelete(`/api/portal/admin/requests/chat/messages/${alert.message_id}`).catch(
      () => null,
    )
    await loadAlertCount()
  }

  // The newest title the admin was told about. Deciding on it leaves an older one as
  // the newest: that is nothing new, and the line stays read.
  const lastTitleSeen = computed(() =>
    Math.max(
      0,
      ...[...seenIds.value]
        .filter(id => id.startsWith(ADULT_MARKS_ID))
        .map(id => Number(id.slice(ADULT_MARKS_ID.length))),
    ),
  )

  function isAlertSeen(alert) {
    if (alert.kind === TOPBAR_ALERT.ADULT_MARKS_PENDING) {
      return alert.latest_id <= lastTitleSeen.value
    }
    return seenIds.value.has(String(alert.id || alert.date))
  }

  async function markAllRead() {
    for (const a of recentAlerts.value) {
      const id = String(a.id || a.date)
      if (!isAlertSeen(a)) {
        seenIds.value.add(id)
        apiPost(`/api/alerts/seen/${encodeURIComponent(id)}`, {}).catch(() => null)
      }
    }
    seenIds.value = new Set(seenIds.value)
    alertCount.value = 0
  }

  function formatDate(dateStr) {
    if (!dateStr) return ''
    return localizedDateTime(new Date(dateStr), {
      day: '2-digit',
      month: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    })
  }

  onMounted(() => {
    loadAlertCount()
    alertTimer = setInterval(loadAlertCount, 30000)
  })
  onUnmounted(() => {
    if (alertTimer) clearInterval(alertTimer)
  })

  return {
    alertCount,
    recentAlerts,
    seenIds,
    loadAlertCount,
    dismissChatReport,
    deleteChatMessage,
    isAlertSeen,
    markAllRead,
    formatDate,
  }
}
