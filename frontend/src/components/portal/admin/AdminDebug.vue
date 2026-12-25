<template>
  <div class="pt-debug">
    <p class="pt-debug-hint">{{ $t('portal.admin.debug.hint') }}</p>

    <TabStrip v-model="tab" :tabs="tabs" />

    <!-- Kept alive: a tool that runs, or a simulation to apply, outlives a look at another tab. -->
    <KeepAlive>
      <AdminDebugMembers
        v-if="tab === DEBUG_TAB.MEMBERS"
        v-model:user-id="userId"
        :users="users"
        :trophies="trophies"
        :member="member"
        :member-failed="memberFailed"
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
        @changed="refresh"
      />
    </KeepAlive>
    <template v-if="tab === DEBUG_TAB.CATALOGUE && !catalogue">
      <DebugLoadFailed v-if="catalogueFailed" @retry="loadCatalogue" />
      <p v-else class="pt-debug-sub">{{ $t('common.loading') }}</p>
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
import { DEBUG_TAB } from '@/constants/adminDebug'

import '@/assets/styles/portal/admin-debug.css'

const { t } = useI18n()

const ICONS = {
  [DEBUG_TAB.MEMBERS]: Users,
  [DEBUG_TAB.CATALOGUE]: Trophy,
  [DEBUG_TAB.MAINTENANCE]: Wrench,
}
const tab = ref(DEBUG_TAB.MEMBERS)
const tabs = computed(() =>
  Object.values(DEBUG_TAB).map(id => ({
    id,
    label: t(`portal.admin.debug.tabs.${id}`),
    icon: ICONS[id],
  })),
)

const {
  users,
  catalogue,
  catalogueFailed,
  userId,
  member,
  memberFailed,
  standings,
  revealed,
  reveal,
  refresh,
  loadCatalogue,
  loadMember,
} = useDebugPage()
const trophies = computed(() => catalogue.value?.items ?? [])
</script>

<!-- Styles externalised to assets/styles/portal/admin-debug.css; the
     extracted CSS keeps a unique class prefix to simulate Vue scoped CSS. -->
