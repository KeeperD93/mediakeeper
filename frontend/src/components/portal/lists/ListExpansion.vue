<template>
  <section class="ale">
    <header v-if="lst.description" class="ale-desc">{{ lst.description }}</header>

    <div class="ale-cols">
      <!-- Items column -->
      <div class="ale-col ale-col--items">
        <div class="ale-col-head">
          <h4>{{ $t('portal.lists.form.name') }}</h4>
          <span class="ale-count">{{ detail?.items_total || 0 }}</span>
        </div>
        <div v-if="loadingItems" class="ale-loading"><MkSpinner size="md" /></div>
        <div v-else-if="!detail?.items?.length" class="ale-empty">—</div>
        <ul v-else class="ale-items">
          <ListItemRow
            v-for="item in detail.items"
            :key="item.id"
            :item="item"
            :copied="copied === item.id"
            :format-date="formatDate"
            @copy="copy($event.title || `#${$event.tmdb_id}`, $event.id)"
            @remove="$emit('remove-item', $event)"
          />
        </ul>
        <PortalLoadMore :show="hasMoreItems" :loading="loadingMore" @load="loadMoreItems" />
        <p v-if="detail?.items_hidden && !loadingItems" class="ale-hidden">
          {{ $t('portal.lists.itemsHidden', { n: detail.items_hidden }, detail.items_hidden) }}
        </p>
      </div>

      <!-- Contributors + history column -->
      <aside v-if="lst.privacy !== 'private'" class="ale-col ale-col--side">
        <ListContributors
          :contributors="allContributors"
          :more="moreContributors"
          :is-owner="lst.is_owner"
          @remove="$emit('remove-contributor', $event)"
          @restore="$emit('restore-contributor', $event)"
        />
        <button v-if="detail?.takes_part" type="button" class="ale-leave" @click="$emit('leave')">
          <LogOut :size="16" />
          {{ $t('portal.lists.contributor.leave') }}
        </button>
        <ListHistory
          v-model:history-open="historyOpen"
          :history="history"
          :loading-history="loadingHistory"
          :action-label="actionLabel"
          :format-date="formatDate"
        />
      </aside>
    </div>
  </section>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { LogOut } from 'lucide-vue-next'
import { usePortalLists } from '@/composables/portal/usePortalLists'
import MkSpinner from '@/components/common/MkSpinner.vue'
import ListItemRow from './ListExpansion/ListItemRow.vue'
import ListContributors from './ListExpansion/ListContributors.vue'
import ListHistory from './ListExpansion/ListHistory.vue'
import PortalLoadMore from '@/components/portal/PortalLoadMore.vue'
import { useCopy } from '@/composables/useCopy'
import { localizedDate } from '@/utils/datetime'

const props = defineProps({
  lst: { type: Object, required: true },
})
defineEmits(['remove-item', 'remove-contributor', 'restore-contributor', 'leave'])

const { t } = useI18n()
const svc = usePortalLists()

const ITEMS_PER_PAGE = 50
const MAX_PAGES_AT_ONCE = 10 // the server gives 500 titles at most
const detail = ref(null)
const contributors = ref([])
const moreContributors = ref(0)
const history = ref([])
const loadingItems = ref(false)
const loadingMore = ref(false)
const loadingHistory = ref(false)
const historyOpen = ref(false)
const { copied, copy } = useCopy()
const page = ref(1)

const hasMoreItems = computed(
  () => (detail.value?.items?.length || 0) < (detail.value?.items_total || 0),
)

// Owner is implicit in the DB — prepend as synthetic row.
const allContributors = computed(() => {
  const owner = {
    id: 'owner',
    user_id: props.lst.owner_id,
    username: props.lst.owner_username || detail.value?.owner_username,
    badge: props.lst.owner_badge || detail.value?.owner_badge,
    muted: props.lst.owner_muted,
    is_owner_row: true,
  }
  return [owner, ...contributors.value.filter(c => c.user_id !== owner.user_id)]
})

async function read(pages) {
  const d = await svc.fetchList(props.lst.id, { page: 1, pageSize: pages * ITEMS_PER_PAGE })
  if (!d || d.error) return
  page.value = pages
  detail.value = d
  contributors.value = d.contributors || []
  moreContributors.value = (d.contributors_total || 0) - contributors.value.length
}

async function readHistory() {
  if (props.lst.privacy === 'private') return
  history.value = (await svc.fetchHistory(props.lst.id, 20)) || []
}

async function load() {
  loadingItems.value = true
  try {
    await read(1)
  } finally {
    loadingItems.value = false
  }
  loadingHistory.value = true
  try {
    await readHistory()
  } finally {
    loadingHistory.value = false
  }
}

async function loadMoreItems() {
  if (loadingMore.value || !hasMoreItems.value) return
  loadingMore.value = true
  try {
    const next = page.value + 1
    const d = await svc.fetchList(props.lst.id, { page: next, pageSize: ITEMS_PER_PAGE })
    if (d && !d.error && d.items?.length) {
      page.value = next
      detail.value = {
        ...detail.value,
        items: [...(detail.value.items || []), ...d.items],
        items_total: d.items_total,
      }
    }
  } finally {
    loadingMore.value = false
  }
}

watch(() => props.lst.id, load, { immediate: true })

// After a change: as many titles as were shown, without the wait nor going back to the top.
async function refresh() {
  await Promise.all([read(Math.min(page.value, MAX_PAGES_AT_ONCE)), readHistory()])
}

defineExpose({ refresh })

function formatDate(iso) {
  if (!iso) return ''
  return localizedDate(new Date(iso))
}

function actionLabel(h) {
  const title = h.title || (h.tmdb_id ? `#${h.tmdb_id}` : '')
  const map = {
    created: t('portal.lists.history.created'),
    added: t('portal.lists.history.added', { title }),
    removed: t('portal.lists.history.removed', { title }),
    copied: t('portal.lists.history.copied'),
    updated: t('portal.lists.history.updated'),
    deleted: t('portal.lists.history.deleted'),
    contributor_added: t('portal.lists.history.contributorAdded'),
    contributor_removed: t('portal.lists.history.contributorRemoved'),
    contributor_muted: t('portal.lists.history.contributorMuted'),
    contributor_unmuted: t('portal.lists.history.contributorUnmuted'),
    owner_muted: t('portal.lists.history.ownerMuted'),
    owner_unmuted: t('portal.lists.history.ownerUnmuted'),
    admin_undeleted: t('portal.lists.history.adminUndeleted'),
  }
  return map[h.action] || h.action
}
</script>

<style scoped>
.ale-leave {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 44px;
  margin-bottom: 16px;
  padding: 8px 14px;
  background: transparent;
  border: 1px solid var(--portal-border-default);
  border-radius: var(--portal-radius-md);
  color: var(--portal-text-body-muted);
  font: inherit;
  font-size: var(--portal-text-xs);
  cursor: pointer;
}
@media (hover: hover) {
  .ale-leave:hover {
    border-color: var(--portal-border-strong);
    color: var(--portal-text-primary);
  }
}
.ale-leave:focus-visible {
  outline: var(--portal-focus-ring);
}
.ale {
  position: relative;
  z-index: 1;
  margin: -10px 0 6px;
  padding: 18px 22px 20px;
  background: linear-gradient(180deg, var(--portal-surface-1), rgb(255, 255, 255, 0.005));
  border: 1px solid var(--portal-border-subtle);
  border-top: none;
  border-radius: 0 0 14px 14px;
}
.ale-desc {
  font-size: var(--portal-text-base);
  color: rgb(255, 255, 255, 0.75);
  padding: 10px 12px;
  margin-bottom: 14px;
  background: rgb(255, 255, 255, 0.03);
  border-left: 3px solid rgb(var(--accent-rgb), 0.55);
  border-radius: 0 8px 8px 0;
}
.ale-cols {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
}
@media (min-width: 900px) {
  .ale-cols {
    grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
  }
}

.ale-col-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}
.ale-col-head h4 {
  font-size: var(--portal-text-3xs);
  font-weight: var(--portal-font-black);
  color: rgb(255, 255, 255, 0.5);
  text-transform: uppercase;
  letter-spacing: var(--portal-tracking-eyebrow);
  margin: 0;
}
.ale-count {
  font-size: var(--portal-text-2xs);
  color: rgb(255, 255, 255, 0.5);
  font-weight: var(--portal-font-bold);
}
.ale-empty {
  color: rgb(255, 255, 255, 0.3);
  font-size: var(--portal-text-xs);
  padding: 12px 0;
  text-align: center;
}
.ale-hidden {
  margin: 10px 0 0;
  color: var(--portal-text-body-muted);
  font-size: var(--portal-text-xs);
}
.ale-loading {
  display: flex;
  justify-content: center;
  padding: 18px;
}

.ale-items {
  list-style: none;
  padding: 0;
  margin: 0;
  max-height: 320px;
  overflow-y: auto;
}
</style>
