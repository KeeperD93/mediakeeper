<template>
  <div class="pt-debug">
    <p class="pt-debug-hint">{{ $t('portal.admin.debug.hint') }}</p>

    <TabStrip v-model="tab" :tabs="tabs" />

    <!-- Kept alive: a tool that runs, or a simulation to apply, outlives a look at another tab. -->
    <KeepAlive>
      <AdminDebugMembers
        v-if="tab === DEBUG_TAB.MEMBERS"
        :users="users"
        :achievements="achievements"
        @changed="loadUsers"
      />
      <AdminDebugMaintenance v-else :achievements="achievements" @changed="loadUsers" />
    </KeepAlive>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Users, Wrench } from 'lucide-vue-next'

import TabStrip from '@/components/common/TabStrip.vue'
import AdminDebugMaintenance from '@/components/portal/admin/AdminDebugMaintenance.vue'
import AdminDebugMembers from '@/components/portal/admin/AdminDebugMembers.vue'
import { useToast } from '@/composables/useToast'
import { usePortalAdminDebug } from '@/composables/portal/usePortalAdminDebug'
import { DEBUG_TAB } from '@/constants/adminDebug'
import { TOAST_TYPE } from '@/constants/toast'

import '@/assets/styles/portal/admin-debug.css'

const { showToast } = useToast()
const { t } = useI18n()
const debugApi = usePortalAdminDebug()

const tab = ref(DEBUG_TAB.MEMBERS)
const tabs = computed(() => [
  { id: DEBUG_TAB.MEMBERS, label: t('portal.admin.debug.tabs.members'), icon: Users },
  { id: DEBUG_TAB.MAINTENANCE, label: t('portal.admin.debug.tabs.maintenance'), icon: Wrench },
])

const users = ref([])
const achievements = ref([])

async function loadUsers() {
  try {
    users.value = await debugApi.listUsers()
  } catch (err) {
    console.error('[AdminDebug.loadUsers]', err)
    showToast(t('portal.admin.debug.errorGeneric'), TOAST_TYPE.ERR)
  }
}

async function loadAchievements() {
  try {
    achievements.value = await debugApi.listAchievements()
  } catch (err) {
    console.error('[AdminDebug.loadAchievements]', err)
    showToast(t('portal.admin.debug.errorGeneric'), TOAST_TYPE.ERR)
  }
}

onMounted(() => {
  loadUsers()
  loadAchievements()
})
</script>

<!-- Styles externalised to assets/styles/portal/admin-debug.css; the
     extracted CSS keeps a unique class prefix to simulate Vue scoped CSS. -->
