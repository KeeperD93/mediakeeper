<template>
  <div class="arr-page">
    <header class="arr-head">
      <div>
        <h1 class="arr-title">
          <span class="arr-title-accent" aria-hidden="true" />
          {{ $t('portal.lists.title') }}
        </h1>
        <p class="arr-sub">{{ $t('portal.lists.subtitle') }}</p>
      </div>
      <button class="arr-create-btn" type="button" @click="openCreate">
        <Plus :size="16" :stroke-width="2.5" />
        {{ $t('portal.lists.createButton') }}
      </button>
    </header>

    <TabStrip
      :model-value="activeTab"
      :tabs="listsTabs"
      placement="top"
      @update:model-value="switchTab"
    />

    <AdminListsTab v-if="activeTab === 'admin' && isAdmin" />
    <FollowedTitles
      v-else-if="activeTab === 'followed'"
      class="arr-followed"
      :media-type="MEDIA_TYPE.TV"
    />

    <template v-else>
      <div v-if="loading" class="arr-loading"><MkSpinner size="md" /></div>

      <div v-else-if="!currentTabLists.length" class="arr-empty">
        <p class="arr-empty-text">
          {{ activeTab === 'mine' ? $t('portal.lists.emptyOwn') : $t('portal.lists.emptyPublic') }}
        </p>
        <button
          v-if="activeTab === 'mine'"
          class="arr-empty-cta"
          type="button"
          data-action="create-list"
          @click="openCreate"
        >
          <Plus :size="16" :stroke-width="2.5" />
          {{ $t('portal.lists.createFirst') }}
        </button>
      </div>

      <div v-else class="arr-list">
        <template v-for="(lst, idx) in currentTabLists" :key="lst.id">
          <ListRow
            :lst="lst"
            :index="idx + 1"
            :expanded="expandedId === lst.id"
            :export-url="svc.exportUrl"
            @toggle="toggleExpand"
            @edit="openEdit"
            @delete="remove"
            @copy-list="copy"
          />
          <ListExpansion
            v-if="expandedId === lst.id"
            ref="expansion"
            :lst="lst"
            @remove-item="onRemoveItem(lst, $event)"
            @remove-contributor="onRemoveContributor(lst, $event)"
            @restore-contributor="onRestoreContributor(lst, $event)"
            @leave="onLeave(lst)"
          />
        </template>
      </div>

      <PortalLoadMore :show="publicHasMore" :loading="loadingMorePublic" @load="loadMorePublic" />
    </template>

    <ListFormModal
      :open="formOpen"
      :initial="formInitial"
      :mode="formMode"
      :busy="saving"
      @close="formOpen = false"
      @submit="onSubmitForm"
    />
  </div>
</template>

<script setup>
import { ref, computed, nextTick, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { usePortalLists } from '@/composables/portal/usePortalLists'
import { resolveScopedError } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { MEDIA_TYPE } from '@/constants/media'
import { TOAST_TYPE } from '@/constants/toast'
import ListFormModal from '@/components/portal/lists/ListFormModal.vue'
import ListRow from '@/components/portal/lists/ListRow.vue'
import ListExpansion from '@/components/portal/lists/ListExpansion.vue'
import AdminListsTab from '@/components/portal/lists/AdminListsTab.vue'
import FollowedTitles from '@/components/portal/follows/FollowedTitles.vue'
import TabStrip from '@/components/common/TabStrip.vue'
import MkSpinner from '@/components/common/MkSpinner.vue'
import PortalLoadMore from '@/components/portal/PortalLoadMore.vue'
import { useConfirm } from '@/composables/useConfirm'
import { useListMemberName } from '@/composables/portal/useListMemberName'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { USER_ROLE } from '@/constants/auth'
import { Plus } from 'lucide-vue-next'

import '@/assets/styles/portal/admin-rich-row-header.css'
import '@/assets/styles/portal/admin-rich-row.css'
import '@/assets/styles/portal/admin-rich-row-info.css'
import '@/assets/styles/portal/admin-rich-row-actions.css'

const { t } = useI18n()
const { showToast } = useToast()
const svc = usePortalLists()
const mkConfirm = useConfirm()
const memberName = useListMemberName()
const { profile } = usePortalAuth()

const isAdmin = computed(() => profile.value?.role === USER_ROLE.ADMIN)
const activeTab = ref('mine')

const listsTabs = computed(() => {
  const tabs = [
    { id: 'mine', label: t('portal.lists.tabMine') },
    { id: 'followed', label: t('portal.lists.tabFollowed') },
    { id: 'public', label: t('portal.lists.tabPublic') },
  ]
  if (isAdmin.value) tabs.push({ id: 'admin', label: t('portal.lists.tabAdmin') })
  return tabs
})
const expandedId = ref(null)
const expansion = ref(null) // one at most, in the list of its v-for
const formOpen = ref(false)
const saving = ref(false)
const formMode = ref('create')
const formInitial = ref({})
const loading = ref(false)

const PUBLIC_PAGE = 50
const loadingMorePublic = ref(false)
const currentTabLists = computed(() =>
  activeTab.value === 'mine' ? svc.lists.value : svc.publicLists.value,
)
const publicHasMore = computed(() => activeTab.value === 'public' && svc.publicHasMore.value)

// A failed action says why: the list code the server gave when known
// (muted, list full…), else the action that failed. Gives null.
async function attempt(where, fallbackKey, action) {
  try {
    return await action()
  } catch (e) {
    console.error(`[PortalLists.${where}]`, e)
    showToast(resolveScopedError('portal.lists.errors', e?.message, fallbackKey), TOAST_TYPE.ERR)
    return null
  }
}

const LOAD_FAILED = 'common.apiError.loadFailed'
const fetchTab = () =>
  activeTab.value === 'mine' ? svc.fetchMyLists() : svc.fetchPublicLists({ limit: PUBLIC_PAGE })

async function loadTab() {
  loading.value = true
  await attempt('loadTab', LOAD_FAILED, fetchTab)
  loading.value = false
}

async function loadMorePublic() {
  if (loadingMorePublic.value || !publicHasMore.value) return
  loadingMorePublic.value = true
  await attempt('loadMorePublic', 'common.apiError.loadFailed', () =>
    svc.fetchPublicLists({ limit: PUBLIC_PAGE, cursor: svc.publicCursor.value, append: true }),
  )
  loadingMorePublic.value = false
}

// The strip is bound one-way on purpose: with ``v-model``, Vue's own
// assignment handler runs first and the guard below swallowed every switch.
async function switchTab(tab) {
  if (activeTab.value === tab) return
  activeTab.value = tab
  expandedId.value = null
  if (tab === 'admin' || tab === 'followed') return // each loads its own
  await loadTab()
}

function toggleExpand(id) {
  expandedId.value = expandedId.value === id ? null : id
}

function openCreate() {
  formMode.value = 'create'
  formInitial.value = {}
  formOpen.value = true
}

function openEdit(lst) {
  formMode.value = 'edit'
  formInitial.value = {
    id: lst.id,
    name: lst.name,
    description: lst.description,
    privacy: lst.privacy,
    content_type: lst.content_type,
    genres: lst.genres || [],
  }
  formOpen.value = true
}

async function onSubmitForm(data) {
  if (saving.value) return
  saving.value = true
  const res = await attempt('onSubmitForm', 'common.apiError.saveFailed', () =>
    formMode.value === 'create' ? svc.createList(data) : svc.updateList(formInitial.value.id, data),
  )
  saving.value = false
  if (res?.success) {
    formOpen.value = false
    showToast(t('common.success'), TOAST_TYPE.OK)
    await loadTab()
  }
}

async function remove(lst) {
  const ok = await mkConfirm({
    title: t('common.confirmTitle.delete'),
    message: t('portal.lists.actions.confirmDelete'),
    variant: 'danger',
    confirmLabel: t('common.delete'),
  })
  if (!ok) return
  const res = await attempt('remove', 'common.apiError.deleteFailed', () => svc.deleteList(lst.id))
  if (res?.success) {
    expandedId.value = null
    await loadTab()
  }
}

async function copy(lst) {
  const res = await attempt('copy', 'common.apiError.saveFailed', () => svc.copyList(lst.id))
  if (res?.success) {
    showToast(t('common.success'), TOAST_TYPE.OK)
    if (activeTab.value === 'mine') await loadTab()
  }
}

async function onRemoveItem(lst, itemId) {
  const res = await attempt('onRemoveItem', 'common.apiError.deleteFailed', () =>
    svc.removeItems(lst.id, { item_ids: [itemId] }),
  )
  if (res?.success) await showChanged()
}

// The open list stays open, unless it is no longer among those of the tab.
async function reread() {
  await attempt('reread', LOAD_FAILED, async () => {
    await fetchTab()
    await nextTick()
    await expansion.value?.[0]?.refresh()
  })
}

async function showChanged() {
  showToast(t('common.success'), TOAST_TYPE.OK)
  await reread()
}

async function onRemoveContributor(lst, contributor) {
  const name = memberName(contributor)
  const titles = { label: t('portal.lists.contributor.removeTitles'), checked: false }
  const sure = await mkConfirm({
    title: t('portal.lists.contributor.removeTitle'),
    message: t('portal.lists.contributor.removeMessage', { name }),
    option: titles,
    variant: 'danger',
    confirmLabel: t('portal.lists.contributor.removeConfirm'),
  })
  if (!sure) return
  const res = await attempt('onRemoveContributor', 'common.apiError.deleteFailed', () =>
    svc.removeContributor(lst.id, contributor.id, { withTitles: titles.checked }),
  )
  await (res?.success ? showChanged() : reread()) // refused: they may have left meanwhile
}

async function onLeave(lst) {
  const sure = await mkConfirm({
    title: t('portal.lists.contributor.leaveTitle'),
    message: t('portal.lists.contributor.leaveMessage', { name: lst.name }),
    variant: 'danger',
    confirmLabel: t('portal.lists.contributor.leaveConfirm'),
  })
  if (!sure) return
  const res = await attempt('onLeave', 'common.apiError.saveFailed', () => svc.leaveList(lst.id))
  if (res?.success) await showChanged()
}

async function onRestoreContributor(lst, contributor) {
  const res = await attempt('onRestoreContributor', 'common.apiError.saveFailed', () =>
    svc.restoreContributor(lst.id, contributor.id),
  )
  await (res?.success ? showChanged() : reread())
}

onMounted(loadTab)
</script>

<style scoped>
/* The create buttons: in the header and in the empty state. */
.arr-create-btn,
.arr-empty-cta {
  padding: 10px 18px;
  min-height: 44px;
  border-radius: var(--radius-btn);
  border: none;
  background: var(--portal-gradient-accent);
  color: var(--portal-text-primary);
  font-weight: var(--portal-font-extrabold);
  cursor: pointer;
  font-size: var(--portal-text-sm);
  letter-spacing: var(--portal-tracking-wide);
  display: inline-flex;
  align-items: center;
  gap: 8px;
  box-shadow: var(--portal-shadow-accent);
  -webkit-tap-highlight-color: transparent;
  transition:
    transform var(--portal-dur-base),
    box-shadow var(--portal-dur-base);
}
@media (hover: hover) {
  .arr-create-btn:hover,
  .arr-empty-cta:hover {
    transform: translateY(-2px);
    box-shadow: var(--portal-shadow-accent-strong);
  }
}
.arr-create-btn:active,
.arr-empty-cta:active {
  transform: scale(0.97);
}

/* Scrolled to the end, its last button clears the "+" of the page. */
.arr-followed {
  margin-bottom: var(--portal-fab-space);
}

.arr-empty-text {
  margin: 0 0 1.25rem;
}
</style>
