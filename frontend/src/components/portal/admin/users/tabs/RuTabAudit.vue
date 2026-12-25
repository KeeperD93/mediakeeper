<template>
  <div class="ru-tab ru-tab-audit">
    <section class="ru-tab-section">
      <h3>{{ $t('requestsAdmin.users.drawer.tabs.audit') }}</h3>
      <div v-if="loading" class="ru-loading">{{ $t('common.loading') }}</div>
      <div v-else-if="!entries.length" class="ru-help">
        {{ $t('requestsAdmin.users.drawer.audit.empty') }}
      </div>
      <ol v-else class="ru-audit-list">
        <li v-for="entry in entries" :key="entry.id" class="ru-audit-item">
          <span class="ru-audit-date">{{ fmt(entry.created_at) }}</span>
          <div class="ru-audit-body">
            <span class="ru-audit-action">
              {{ $t(`requestsAdmin.users.audit.${entry.action}`, entry.action) }}
            </span>
            <span v-if="describe(entry)" class="ru-audit-detail">{{ describe(entry) }}</span>
          </div>
        </li>
      </ol>
      <PortalLoadMore :show="hasMore" :loading="loadingMore" @load="loadMore" />
    </section>
  </div>
</template>

<script setup>
import { ref, watch, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { usePortalAdminUsers } from '@/composables/portal/usePortalAdminUsers'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { QUOTA_MODE } from '@/constants/portalAdminUsers'
import { localizedDate, localizedDateTime } from '@/utils/datetime'
import PortalLoadMore from '@/components/portal/PortalLoadMore.vue'

const props = defineProps({ user: { type: Object, required: true } })
const api = usePortalAdminUsers()
const { showToast } = useToast()
const { t, te } = useI18n()

const AUDIT_PAGE = 100
const loading = ref(false)
const loadingMore = ref(false)
const entries = ref([])
const hasMore = ref(false)
const auditCursor = ref(null)

async function load() {
  const uid = props.user?.id
  if (!uid) return
  loading.value = true
  // Reset paging up front so a fast user-switch can't reuse the old cursor.
  hasMore.value = false
  auditCursor.value = null
  try {
    const res = await api.fetchAudit(uid, { limit: AUDIT_PAGE })
    // Drop the response if the drawer already switched to another user.
    if (uid !== props.user?.id) return
    entries.value = res?.items || []
    hasMore.value = !!res?.has_more
    auditCursor.value = res?.next_cursor || null
  } catch (e) {
    console.error('[RuTabAudit.load] failed', e)
    showToast(t('common.networkError'), TOAST_TYPE.ERR)
  } finally {
    loading.value = false
  }
}

async function loadMore() {
  if (loadingMore.value || !hasMore.value) return
  const uid = props.user?.id
  loadingMore.value = true
  try {
    const res = await api.fetchAudit(uid, {
      limit: AUDIT_PAGE,
      cursor: auditCursor.value,
    })
    if (uid !== props.user?.id) return
    const items = res?.items || []
    entries.value = [...entries.value, ...items]
    hasMore.value = !!res?.has_more
    auditCursor.value = res?.next_cursor || null
  } finally {
    loadingMore.value = false
  }
}

watch(() => props.user.id, load)
onMounted(load)

function fmt(value) {
  if (!value) return '—'
  try {
    return localizedDateTime(new Date(value))
  } catch {
    return value
  }
}

function tRole(role) {
  const key = `requestsAdmin.users.filters.role.${role}`
  return te(key) ? t(key) : role
}

function tField(key) {
  const i18nKey = `requestsAdmin.users.drawer.identity.${key}`
  return te(i18nKey) ? t(i18nKey) : key
}

function tPerm(key) {
  const i18nKey = `requestsAdmin.users.permissions.${key}`
  return te(i18nKey) ? t(i18nKey) : key
}

const _QUOTA_FIELD_LABELS = {
  max_allowed: 'maxAllowed',
  unlimited: 'unlimited',
  auto_approve: 'autoApprove',
  mode: 'mode',
  auto_min: 'autoMin',
  auto_max: 'autoMax',
}

function tQuotaField(key) {
  const i18nKey = `requestsAdmin.users.drawer.quota.${_QUOTA_FIELD_LABELS[key] || key}`
  return te(i18nKey) ? t(i18nKey) : key
}

function tQuotaMode(value) {
  const key =
    value === QUOTA_MODE.AUTO ? 'modeAuto' : value === QUOTA_MODE.MANUAL ? 'modeManual' : null
  return key ? t(`requestsAdmin.users.drawer.quota.${key}`) : String(value)
}

function fmtQuotaValue(field, value) {
  if (field === 'mode') return tQuotaMode(value)
  if (typeof value === 'boolean') return value ? t('common.yes') : t('common.no')
  return value
}

// Audit stores {from,to} per field; show the values plus a signed delta for
// numbers so the trail reflects the actual change, not just the field name.
function quotaFieldDetail(field, change) {
  const label = tQuotaField(field)
  if (!change || typeof change !== 'object' || !('from' in change && 'to' in change)) {
    return label
  }
  const { from, to } = change
  if (typeof from === 'number' && typeof to === 'number') {
    const delta = to - from
    return `${label} : ${from} → ${to} (${delta > 0 ? '+' : ''}${delta})`
  }
  return `${label} : ${fmtQuotaValue(field, from)} → ${fmtQuotaValue(field, to)}`
}

function fmtDate(value) {
  if (!value) return t('requestsAdmin.users.drawer.audit.noLimit')
  try {
    return localizedDate(new Date(value))
  } catch {
    return value
  }
}

function describe(entry) {
  const a = entry.action
  const p = entry.payload || {}
  if (a === 'user.role_changed' && p.from && p.to) {
    return t('requestsAdmin.users.drawer.audit.roleChange', {
      from: tRole(p.from),
      to: tRole(p.to),
    })
  }
  if (a === 'user.identity_updated' && Array.isArray(p.changed) && p.changed.length) {
    return t('requestsAdmin.users.drawer.audit.identityChange', {
      fields: p.changed.map(tField).join(', '),
    })
  }
  if (a === 'user.access_window_set') {
    return t('requestsAdmin.users.drawer.audit.accessWindow', {
      from: fmtDate(p.start),
      to: fmtDate(p.end),
    })
  }
  if (a === 'user.access_extended' && p.months) {
    return t('requestsAdmin.users.drawer.audit.accessExtended', { months: p.months })
  }
  if (a === 'user.permissions_changed' && p.changed) {
    const parts = []
    for (const [key, val] of Object.entries(p.changed)) {
      const to = val && typeof val === 'object' && 'to' in val ? val.to : val
      const verb = to
        ? t('requestsAdmin.users.drawer.audit.permEnabled')
        : t('requestsAdmin.users.drawer.audit.permDisabled')
      parts.push(`${tPerm(key)} → ${verb}`)
    }
    return parts.join(' · ')
  }
  if (a === 'user.emby_disabled' && p.error) {
    return t('requestsAdmin.users.drawer.audit.embyError', { error: p.error })
  }
  if (a === 'user.emby_link_changed') {
    if (!p.emby_username) return t('requestsAdmin.users.drawer.audit.embyReleased')
    const key = p.replaced ? 'embyReplaced' : 'embyLinked'
    return t(`requestsAdmin.users.drawer.audit.${key}`, { name: p.emby_username })
  }
  if (a === 'user.emby_access_closed') {
    const key = `requestsAdmin.users.drawer.audit.embyClosed.${p.reason}`
    return te(key) ? t(key) : ''
  }
  if (a === 'user.tags_updated' && Array.isArray(p.tags)) {
    return p.tags.length
      ? t('requestsAdmin.users.drawer.audit.tagsSet', { tags: p.tags.join(', ') })
      : t('requestsAdmin.users.drawer.audit.tagsCleared')
  }
  if (a === 'user.notification_sent' && p.title) {
    return t('requestsAdmin.users.drawer.audit.notification', { title: p.title })
  }
  if (a === 'user.quota_changed' && p.changed) {
    const fields = Object.entries(p.changed)
      .map(([field, change]) => quotaFieldDetail(field, change))
      .join(' · ')
    const key = p.source === 'auto' ? 'quotaAuto' : 'quotaChange'
    return t(`requestsAdmin.users.drawer.audit.${key}`, { fields })
  }
  return ''
}
</script>
