<template>
  <header class="mk-topbar">
    <!-- Left: burger + breadcrumb -->
    <div class="tb-left">
      <button class="tb-burger" @click="emit('toggleMobile')">
        <Menu :size="20" :stroke-width="2" />
      </button>

      <div class="tb-breadcrumb">
        <span class="tb-page-title">{{ pageTitle }}</span>
        <span v-if="pageSubtitle" class="tb-page-sub">{{ pageSubtitle }}</span>
      </div>
    </div>

    <!-- Right: actions -->
    <div class="tb-right">
      <!-- "Customize" trigger on /dashboard. Dispatches a window-level
           event the dashboard view listens for. The dashboard then
           enters its edit mode (grid drag on desktop, long-press
           reorder on mobile) since the two surfaces live in separate
           router subtrees. -->
      <button
        v-if="isOnDashboard"
        class="tb-action-btn tb-customize-btn"
        :title="$t('dashboard.customize')"
        :aria-label="$t('dashboard.customize')"
        @click="dispatchDashboardEdit"
      >
        <LayoutGrid :size="18" :stroke-width="1.8" />
      </button>

      <!-- Donation / support panel (MediaKeeper project links for the operator) -->
      <button
        class="tb-action-btn tb-heart"
        type="button"
        :title="$t('donation.panelTitle')"
        :aria-label="$t('donation.panelTitle')"
        @click="donationOpen = true"
      >
        <Heart :size="18" fill="currentColor" stroke="currentColor" :stroke-width="1.5" />
      </button>

      <!-- Notifications bell -->
      <div ref="notifRef" class="tb-action-wrap">
        <button
          class="tb-action-btn"
          :class="{ 'has-notif': alertCount > 0 }"
          :title="$t('topbar.notifications')"
          @click="toggleNotifPanel"
        >
          <Bell :size="18" :stroke-width="1.8" />
          <span v-if="alertCount > 0" class="tb-badge">
            {{ alertCount > 9 ? '9+' : alertCount }}
          </span>
        </button>

        <Teleport to="body">
          <transition name="tb-dd">
            <div v-if="showNotifPanel" class="tb-notif-dropdown" :style="notifDdPos" @click.stop>
              <div class="tb-notif-header">
                <span>{{ $t('topbar.notifications') }}</span>
              </div>
              <div class="tb-notif-list">
                <p v-if="recentAlerts.length === 0" class="tb-notif-empty">
                  {{ $t('topbar.noNotifications') }}
                </p>
                <div
                  v-for="a in recentAlerts"
                  :key="a.id || a.date"
                  class="tb-notif-item"
                  :class="{
                    unread: !isAlertSeen(a),
                    'tb-notif-item--chat': a.kind === 'chat_report',
                  }"
                >
                  <div class="tb-notif-content">
                    <p class="tb-notif-text">
                      <template v-if="a.kind === 'chat_report'">
                        <span class="tb-notif-pill">{{ t('requestsAdmin.chatReport.pill') }}</span>
                        {{ t('requestsAdmin.chatReport.reportedMessage', { message: a.name }) }}
                      </template>
                      <template v-else>
                        <span v-if="a.kind === 'feedback_pending'" class="tb-notif-pill">
                          {{ t('feedback.moderation.pill') }}
                        </span>
                        {{ a.name }}
                      </template>
                    </p>
                    <p v-if="a.author_name" class="tb-notif-date">
                      — {{ a.author_name }} · {{ formatDate(a.date) }}
                    </p>
                    <p v-else class="tb-notif-date">{{ formatDate(a.date) }}</p>
                    <div v-if="a.kind === 'chat_report'" class="tb-notif-actions">
                      <button class="tb-notif-act" @click.stop="dismissChatReport(a)">
                        {{ $t('requestsAdmin.chatReport.dismiss') }}
                      </button>
                      <button
                        v-if="!a.message_deleted"
                        class="tb-notif-act tb-notif-act--danger"
                        @click.stop="deleteChatMessage(a)"
                      >
                        {{ $t('requestsAdmin.chatReport.delete') }}
                      </button>
                    </div>
                    <div v-if="a.kind === 'feedback_pending'" class="tb-notif-actions">
                      <button class="tb-notif-act" @click.stop="openModeration">
                        {{ t('feedback.moderation.open') }}
                      </button>
                    </div>
                  </div>
                  <span v-if="!isAlertSeen(a)" class="tb-notif-dot" />
                </div>
              </div>
            </div>
          </transition>
        </Teleport>
      </div>

      <!-- User avatar dropdown -->
      <div ref="userRef" class="tb-action-wrap">
        <button class="tb-user-btn" @click="showUserMenu = !showUserMenu">
          <MkAvatar
            :src="avatarUrl"
            :name="username || userInitial"
            :size="28"
            :tier="userTier"
            class="tb-avatar-mk"
          />
          <span class="tb-username">{{ username }}</span>
          <ChevronDown
            class="tb-chevron"
            :class="{ open: showUserMenu }"
            :size="12"
            :stroke-width="2.5"
          />
        </button>

        <Teleport to="body">
          <transition name="tb-dd">
            <div v-if="showUserMenu" class="tb-user-dropdown" :style="userDdPos" @click.stop>
              <div class="tb-user-header">
                <MkAvatar
                  :src="avatarUrl"
                  :name="username || userInitial"
                  :size="40"
                  :tier="userTier"
                />
                <div>
                  <p class="tb-user-name">{{ username }}</p>
                  <p class="tb-user-role">{{ $t('common.administrator') }}</p>
                </div>
              </div>
              <div class="tb-user-sep" />
              <button v-if="canReportFeedback" class="tb-user-item" @click="openFeedback">
                <Bug :size="16" :stroke-width="1.8" />
                <span>{{ t('feedback.menuEntry') }}</span>
              </button>
              <button class="tb-user-item" @click="handleLogout">
                <LogOut :size="16" :stroke-width="1.8" />
                <span>{{ t('topbar.logout') }}</span>
              </button>
            </div>
          </transition>
        </Teleport>
      </div>
    </div>

    <DonationOverlay
      :open="donationOpen"
      is-admin
      :donation="donation"
      @close="donationOpen = false"
    />
    <FeedbackModal :open="feedbackOpen" :can-moderate="true" @close="feedbackOpen = false" />
  </header>
</template>

<script setup>
import { computed, ref, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuth } from '@/composables/useAuth'
import { useSignOut } from '@/composables/useSignOut'
import { useTopbarAlerts } from '@/composables/useTopbarAlerts'
import { useDonationConfig } from '@/composables/useDonationConfig'
import { useFeedbackConfig } from '@/composables/useFeedbackConfig'
import { rootZoom } from '@/utils/zoom'
import { Bell, Bug, ChevronDown, Heart, LayoutGrid, LogOut, Menu } from 'lucide-vue-next'
import MkAvatar from '@/components/common/MkAvatar.vue'
import DonationOverlay from '@/components/common/DonationOverlay.vue'
import FeedbackModal from '@/components/feedback/FeedbackModal.vue'
import { DASHBOARD_EDIT_EVENT } from '@/constants/dashboardEvents'
import '@/assets/styles/app-topbar.css'
import '@/assets/styles/app-topbar-dropdowns.css'

const emit = defineEmits(['toggleMobile'])

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const { user } = useAuth()
const { signOut } = useSignOut()

const {
  alertCount,
  recentAlerts,
  dismissChatReport,
  deleteChatMessage,
  isAlertSeen,
  markAllRead,
  formatDate,
} = useTopbarAlerts()

const showNotifPanel = ref(false)
const showUserMenu = ref(false)
const donationOpen = ref(false)
const { donation, loadDonation } = useDonationConfig()
const feedbackOpen = ref(false)
const { config: feedbackConfig, loadFeedbackConfig } = useFeedbackConfig()
const canReportFeedback = computed(
  () => !!(feedbackConfig.value?.enabled && feedbackConfig.value?.webhook_configured),
)
const notifRef = ref(null)
const userRef = ref(null)
const notifDdPos = ref({})
const userDdPos = ref({})

const username = computed(() => user.value?.username || '')
const userInitial = computed(() => (username.value || '?')[0].toUpperCase())
const avatarUrl = computed(() => user.value?.avatar_url || null)
const userTier = computed(() => user.value?.tier || 'bronze')
const isOnDashboard = computed(() => route.name === 'dashboard')

function dispatchDashboardEdit() {
  window.dispatchEvent(new Event(DASHBOARD_EDIT_EVENT))
}

function openModeration() {
  showNotifPanel.value = false
  router.push('/feedback')
}

const pageTitle = computed(() => {
  if (route.meta?.titleKey) return t(route.meta.titleKey)
  return route.meta?.title || t('sidebar.dashboard')
})
const pageSubtitle = computed(() => {
  if (route.meta?.subtitleKey) return t(route.meta.subtitleKey)
  return route.meta?.subtitle || ''
})

function positionDropdown(refEl, posRef, { fullWidthOnMobile = false } = {}) {
  if (!refEl.value) return
  const rect = refEl.value.getBoundingClientRect()
  const isDesktopVp = window.innerWidth >= 768
  if (fullWidthOnMobile && !isDesktopVp) {
    posRef.value = {
      position: 'fixed',
      top: rect.bottom + 8 + 'px',
      left: '8px',
      right: '8px',
      maxWidth: 'calc(100vw - 16px)',
      zIndex: 9999,
    }
    return
  }
  // admin zoom: divide the final position by the factor so the fixed dropdown
  // lands under its trigger (utils/zoom).
  const z = rootZoom()
  posRef.value = {
    position: 'fixed',
    top: (rect.bottom + 8) / z + 'px',
    right: (window.innerWidth - rect.right) / z + 'px',
    zIndex: 9999,
  }
}

function onClickOutside(e) {
  if (notifRef.value && !notifRef.value.contains(e.target)) {
    const dd = document.querySelector('.tb-notif-dropdown')
    if (dd && dd.contains(e.target)) return
    showNotifPanel.value = false
  }
  if (userRef.value && !userRef.value.contains(e.target)) {
    const dd = document.querySelector('.tb-user-dropdown')
    if (dd && dd.contains(e.target)) return
    showUserMenu.value = false
  }
}

function onKeydown(e) {
  if (e.key === 'Escape') {
    showNotifPanel.value = false
    showUserMenu.value = false
  }
}

watch(showNotifPanel, v => {
  if (v) positionDropdown(notifRef, notifDdPos, { fullWidthOnMobile: true })
})
watch(showUserMenu, v => {
  if (v) positionDropdown(userRef, userDdPos)
})

onMounted(() => {
  document.addEventListener('click', onClickOutside)
  document.addEventListener('keydown', onKeydown)
  loadDonation()
  loadFeedbackConfig()
})

onUnmounted(() => {
  document.removeEventListener('click', onClickOutside)
  document.removeEventListener('keydown', onKeydown)
})

function toggleNotifPanel() {
  showNotifPanel.value = !showNotifPanel.value
  // Opening the panel is the read action — clears the badge and
  // flags every listed alert on the server.
  if (showNotifPanel.value && alertCount.value > 0) markAllRead()
}

function openFeedback() {
  showUserMenu.value = false
  feedbackOpen.value = true
}

function handleLogout() {
  showUserMenu.value = false
  signOut()
}
</script>
