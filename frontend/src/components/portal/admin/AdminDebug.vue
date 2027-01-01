<template>
  <div class="pt-debug">
    <p class="pt-debug-hint">{{ $t('portal.admin.debug.hint') }}</p>

    <TabStrip v-model="tab" :tabs="tabs" />

    <DebugLoadFailed v-if="listsFailed" class="pt-debug-failed" @retry="refresh" />

    <!-- Kept alive: a tool that runs, or a simulation to apply, outlives a look at another tab. -->
    <KeepAlive>
      <AdminDebugMembers
        v-if="tab === DEBUG_TAB.MEMBERS"
        v-model:user-id="userId"
        :users="users"
        :trophies="trophies"
        :member="member"
        :member-failed="memberFailed"
        :member-reading="memberReading"
        :standings="standings"
        :revealed="revealed"
        @changed="refresh"
        @retry="loadMember"
      />
      <AdminDebugCatalogue
        v-else-if="tab === DEBUG_TAB.CATALOGUE && catalogue"
        v-model:user-id="userId"
        :trophies="trophies"
        :finished-means="catalogue.finished_means"
        :users="users"
        :standings="standings"
        :revealed="revealed"
        @reveal="reveal"
      />
      <AdminDebugMaintenance
        v-else-if="tab === DEBUG_TAB.MAINTENANCE"
        :achievements="trophies"
        :revealed="revealed"
        @reveal="reveal"
        @changed="refresh"
      />
    </KeepAlive>
    <template v-if="tab === DEBUG_TAB.CATALOGUE && !catalogue">
      <p v-if="!catalogueFailed" class="pt-debug-sub">{{ $t('common.loading') }}</p>
    </template>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Trophy, Users, Wrench } from 'lucide-vue-next'

import TabStrip from '@/components/common/TabStrip.vue'
import AdminDebugCatalogue from '@/components/portal/admin/AdminDebugCatalogue.vue'
import AdminDebugMaintenance from '@/components/portal/admin/AdminDebugMaintenance.vue'
import AdminDebugMembers from '@/components/portal/admin/AdminDebugMembers.vue'
import DebugLoadFailed from '@/components/portal/admin/debug/DebugLoadFailed.vue'
import { useDebugPage } from '@/composables/portal/useDebugPage'
import { useRecalcAwaited } from '@/composables/portal/useRecalcAwaited'
import { DEBUG_TAB } from '@/constants/adminDebug'

import '@/assets/styles/portal/admin-debug.css'

const { t } = useI18n()

const ICONS = {
  [DEBUG_TAB.MEMBERS]: Users,
  [DEBUG_TAB.CATALOGUE]: Trophy,
  [DEBUG_TAB.MAINTENANCE]: Wrench,
}
const { isAwaited } = useRecalcAwaited()
const tab = ref(DEBUG_TAB.MEMBERS)
const tabs = computed(() =>
  Object.values(DEBUG_TAB).map(id => ({
    id,
    label: t(`portal.admin.debug.tabs.${id}`),
    icon: ICONS[id],
    badge: id === DEBUG_TAB.MAINTENANCE && isAwaited.value ? '!' : null,
    badgeVariant: 'warn',
  })),
)

const {
  users,
  usersFailed,
  catalogue,
  catalogueFailed,
  userId,
  member,
  memberFailed,
  memberReading,
  standings,
  revealed,
  reveal,
  refresh,
  loadMember,
} = useDebugPage()
const trophies = computed(() => catalogue.value?.items ?? [])
// Whatever tab is open: without them, an empty list would pass for the truth.
const listsFailed = computed(() => usersFailed.value || (catalogueFailed.value && !catalogue.value))
</script>

<!-- Styles externalised to assets/styles/portal/admin-debug.css; the
     extracted CSS keeps a unique class prefix to simulate Vue scoped CSS. -->
