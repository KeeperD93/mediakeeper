<template>
  <!--
    Quick menu of the portal, at the bottom right of every page: the MediaKeeper owl opens
    a panel that names each thing it holds. A click outside or Escape closes it.
  -->
  <Teleport to="body">
    <div ref="fabRef" class="pt-fab" @keydown.esc="onEscape">
      <!-- A disclosure, not aria-haspopup: the entries are plain buttons in the tab
           order, not a role="menu" with arrow keys. -->
      <button
        ref="mainRef"
        type="button"
        class="pt-fab-main"
        :class="{ 'pt-fab-main--open': open }"
        :aria-label="
          showMainBadge
            ? $t('portal.nav.quickActionsUnread', { n: unreadCount }, unreadCount)
            : $t('portal.nav.quickActions')
        "
        :aria-expanded="open"
        :aria-controls="menuId"
        @click.stop="toggle"
      >
        <img :src="BRAND_OWL_SRC" alt="" class="pt-fab-owl" />
        <!-- Unread messages: here while closed, on the chat once open. -->
        <span v-if="showMainBadge" class="pt-fab-badge pt-fab-badge--main">{{ unreadShown }}</span>
      </button>

      <!-- After the button, so Tab walks the entries once open; drawn above it. -->
      <div :id="menuId" class="pt-fab-sub">
        <Transition name="pt-fab-pop">
          <div v-if="open" class="pt-fab-menu">
            <button
              v-for="entry in entries"
              :key="entry.key"
              type="button"
              class="pt-fab-btn"
              :aria-label="entry.unread || $t(entry.title)"
              :aria-describedby="`${menuId}-${entry.key}`"
              @click="entry.run"
            >
              <span class="pt-fab-ic"><component :is="entry.icon" :size="20" /></span>
              <span class="pt-fab-words">
                <b>{{ $t(entry.title) }}</b>
                <small :id="`${menuId}-${entry.key}`">
                  {{ $t(`portal.quickMenu.${entry.key}`) }}
                </small>
              </span>
              <span v-if="entry.unread" class="pt-fab-badge">{{ unreadShown }}</span>
            </button>
          </div>
        </Transition>
      </div>

      <!-- Shown once, to a member who just ended the welcome tour. -->
      <div class="pt-fab-hint-slot" role="status">
        <Transition name="pt-fab-pop">
          <p v-if="hint && !open" class="pt-fab-hint">
            {{ $t(chatAllowed ? 'portal.quickMenu.hint' : 'portal.quickMenu.hintNoChat') }}
          </p>
        </Transition>
      </div>
    </div>

    <!-- After the cluster on purpose: same layer, so the panel paints above the owl. -->
    <ChatPanel v-if="chatOpen" @close="closeChat" />
    <EventCreateModal v-if="eventModalOpen" @close="closeEventModal" />
  </Teleport>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, onBeforeUnmount, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import ChatPanel from './ChatPanel.vue'
import EventCreateModal from './EventCreateModal.vue'
import { useOpenFromUrl } from '@/composables/portal/useOpenFromUrl'
import { usePortalChat } from '@/composables/portal/usePortalChat'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { BRAND_OWL_SRC } from '@/constants/brand'
import { PORTAL_OVERLAY } from '@/constants/portal'
import { CalendarPlus, Dices, MessageSquare } from 'lucide-vue-next'

const props = defineProps({
  // Points at the button: the member just ended the welcome tour, which hid it.
  hint: { type: Boolean, default: false },
})
const emit = defineEmits(['open-surprise', 'hint-seen'])

const { t } = useI18n()
const { unreadCount, markRead } = usePortalChat()
const { profile } = usePortalAuth()

const open = ref(false)
const chatOpen = ref(false)
const eventModalOpen = ref(false)
const fabRef = ref(null)
const mainRef = ref(null)
const menuId = useId()
const chatAllowed = computed(() => profile.value?.chat_enabled !== false)
const showMainBadge = computed(() => !open.value && chatAllowed.value && unreadCount.value > 0)
const unreadShown = computed(() => (unreadCount.value > 99 ? '99+' : unreadCount.value))

const entries = computed(() => {
  const unread =
    unreadCount.value > 0 && t('portal.chatUnread', { n: unreadCount.value }, unreadCount.value)
  const chat = { key: 'chat', icon: MessageSquare, title: 'portal.chat', unread, run: onChat }
  return [
    ...(chatAllowed.value ? [chat] : []),
    { key: 'surprise', icon: Dices, title: 'portal.surprise.title', run: onSurprise },
    { key: 'night', icon: CalendarPlus, title: 'portal.quickMenu.nightTitle', run: onNight },
  ]
})

function toggle() {
  open.value = !open.value
  seeHint()
}
function seeHint() {
  if (props.hint) emit('hint-seen')
}

function openChat() {
  if (!chatAllowed.value) return
  chatOpen.value = true
  markRead()
}
function closeChat() {
  chatOpen.value = false
}
function onChat() {
  if (chatOpen.value) closeChat()
  else openChat()
  open.value = false
}
function onSurprise() {
  emit('open-surprise')
  open.value = false
}
function onNight() {
  eventModalOpen.value = true
  open.value = false
}
// The button that opened the window left with the menu: the keyboard goes back to the owl.
async function closeEventModal() {
  eventModalOpen.value = false
  await nextTick()
  mainRef.value.focus()
}
useOpenFromUrl(PORTAL_OVERLAY.CHAT, openChat)

function onEscape() {
  if (!open.value) return
  open.value = false
  mainRef.value.focus()
}

// Any click elsewhere closes the menu, and the hint wherever it lands.
function onClick(e) {
  if (fabRef.value?.contains(e.target) && !e.target.closest('.pt-fab-hint')) return
  open.value = false
  seeHint()
}
onMounted(() => document.addEventListener('click', onClick, true))
onBeforeUnmount(() => document.removeEventListener('click', onClick, true))
</script>

<style scoped>
.pt-fab {
  position: fixed;
  right: 14px;
  bottom: calc(14px + var(--portal-bottom-nav-space));
  z-index: var(--portal-z-fab);
}
@media (min-width: 768px) {
  .pt-fab {
    right: 24px;
    bottom: 24px;
  }
}

/* ─── The owl ─── */
.pt-fab-main {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--portal-touch-target);
  height: var(--portal-touch-target);
  padding: 0;
  border: 1px solid var(--portal-fab-border);
  border-radius: var(--portal-radius-lg);
  background: var(--portal-fab-bg);
  box-shadow: var(--portal-shadow-fab);
  cursor: pointer;
  transition:
    transform var(--portal-dur-med) var(--portal-ease-swift),
    border-color var(--portal-dur-med) ease,
    box-shadow var(--portal-dur-med) ease;
}
.pt-fab-owl {
  width: 34px;
  height: 34px;
  filter: drop-shadow(0 0 5px var(--portal-fab-glow));
  transition: transform var(--portal-dur-med) var(--portal-ease-swift);
}
.pt-fab-main--open {
  border-color: var(--portal-fab-border-lit);
  box-shadow: var(--portal-shadow-fab-lit);
}
.pt-fab-main:active {
  transform: scale(0.95);
}
@media (hover: hover) {
  .pt-fab-main:hover {
    border-color: var(--portal-fab-border-lit);
    box-shadow: var(--portal-shadow-fab-lit);
  }
  .pt-fab-main:hover .pt-fab-owl {
    transform: scale(1.08);
  }
}
/* ─── What it opens ─── */
.pt-fab-menu,
.pt-fab-hint {
  position: absolute;
  right: 0;
  bottom: calc(100% + var(--portal-space-3));
  border: 1px solid var(--portal-border-strong);
  border-radius: var(--portal-radius-xl);
  background: var(--portal-panel-bg-dark);
  backdrop-filter: var(--portal-blur-lg);
  -webkit-backdrop-filter: var(--portal-blur-lg);
  box-shadow: var(--portal-shadow-popup);
  color: var(--portal-text-primary);
  transform-origin: 100% 100%;
}
.pt-fab-menu {
  display: flex;
  flex-direction: column;
  width: 292px;
  max-width: calc(100vw - 28px);
  padding: var(--portal-space-2);
}
.pt-fab-btn {
  display: flex;
  align-items: center;
  gap: var(--portal-space-3-5);
  width: 100%;
  min-height: var(--portal-touch-target);
  padding: var(--portal-space-2-5);
  border: none;
  border-radius: var(--portal-radius-lg);
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition: background var(--portal-dur-fast) ease;
}
.pt-fab-btn:active {
  background: var(--portal-surface-4);
}
@media (hover: hover) {
  .pt-fab-btn:hover {
    background: var(--portal-surface-4);
  }
}
.pt-fab-main:focus-visible,
.pt-fab-btn:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
.pt-fab-ic {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: var(--portal-radius-md);
  background: var(--portal-fab-tint);
  color: var(--portal-accent-200);
}
.pt-fab-words {
  flex: 1;
  min-width: 0;
}
.pt-fab-words b,
.pt-fab-words small {
  display: block;
}
.pt-fab-words b {
  font-size: var(--portal-text-base);
  font-weight: var(--portal-font-bold);
}
.pt-fab-words small {
  font-size: var(--portal-text-xs);
  color: var(--portal-text-muted-solid);
}

/* ─── Shown once, after the tour ─── */
.pt-fab-hint {
  width: 232px;
  margin: 0;
  padding: var(--portal-space-3-5) var(--portal-space-4);
  border-color: var(--portal-fab-border-lit);
  font-size: var(--portal-text-base);
  line-height: var(--portal-lh-normal);
}
/* Its tail, down to the middle of the owl. */
.pt-fab-hint::after {
  content: '';
  position: absolute;
  right: 15px;
  bottom: -7px;
  width: 12px;
  height: 12px;
  border: solid var(--portal-fab-border-lit);
  border-width: 0 1px 1px 0;
  background: var(--portal-chrome-bg);
  transform: rotate(45deg);
}

/* Unread messages */
.pt-fab-badge {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 4px;
  border-radius: var(--portal-radius-sm);
  background: var(--portal-color-error);
  color: var(--portal-text-primary);
  font-size: var(--portal-text-2xs);
  font-weight: var(--portal-font-bold);
}
/* On the corner of the owl, ringed with the page so that it stays legible. */
.pt-fab-badge--main {
  position: absolute;
  top: -6px;
  right: -6px;
  box-shadow: 0 0 0 2px var(--portal-bg-primary);
}

.pt-fab-pop-enter-active {
  transition:
    opacity var(--portal-dur-base) ease,
    transform var(--portal-dur-slow) var(--portal-ease-swift);
}
.pt-fab-pop-leave-active {
  transition:
    opacity var(--portal-dur-fast) ease,
    transform var(--portal-dur-fast) ease;
}
.pt-fab-pop-enter-from,
.pt-fab-pop-leave-to {
  opacity: 0;
  transform: translateY(12px) scale(0.95);
}
@media (prefers-reduced-motion: reduce) {
  .pt-fab-main,
  .pt-fab-owl,
  .pt-fab-pop-enter-active,
  .pt-fab-pop-leave-active {
    transition: none;
  }
}
</style>
