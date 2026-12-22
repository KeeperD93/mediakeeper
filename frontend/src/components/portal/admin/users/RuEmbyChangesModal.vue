<template>
  <Teleport to="body">
    <transition name="atl-fade">
      <div
        v-if="open"
        class="atl-overlay mk-modal-sheet"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        @click.self="close"
      >
        <div ref="panelRef" class="atl-panel mk-modal-sheet-panel ru-import-panel" tabindex="-1">
          <div class="atl-header">
            <h2 :id="titleId" class="atl-title">
              {{ $t('requestsAdmin.users.embyChanges.title') }}
            </h2>
            <button
              ref="closeBtnRef"
              class="atl-close"
              type="button"
              :aria-label="$t('common.close')"
              @click="close"
            >
              <X :size="14" />
            </button>
          </div>
          <p class="ru-import-sub">
            {{ $t(`requestsAdmin.users.embyChanges.${reinstalled ? 'reinstalled' : 'intro'}`) }}
          </p>
          <p class="ru-import-sub">{{ $t('requestsAdmin.users.embyChanges.effect') }}</p>

          <div class="atl-body">
            <ul class="ru-import-list">
              <li v-for="change in changes" :key="change.profile_id" class="ru-import-row">
                <label>
                  <input
                    type="checkbox"
                    :checked="chosen.includes(change)"
                    :disabled="change.holders.length > 0"
                    @change="toggle(change)"
                  />
                  <div class="ru-import-info">
                    <span class="ru-import-name">
                      {{ change.username }}
                      <RuAccountBadges :account="change" />
                    </span>
                    <span v-for="line in describe(change)" :key="line" class="ru-import-meta">
                      {{ line }}
                    </span>
                    <span
                      v-for="other in change.releases"
                      :key="other.profile_id"
                      class="ru-import-meta"
                    >
                      {{ loses(other) }}
                      <RuAccountBadges :account="other" />
                    </span>
                  </div>
                </label>
              </li>
            </ul>
          </div>

          <footer class="ru-import-footer">
            <button type="button" class="ru-btn ru-btn--ghost" @click="close">
              {{ $t('common.cancel') }}
            </button>
            <button
              type="button"
              class="ru-btn ru-btn--primary"
              :disabled="busy || !chosen.length"
              @click="apply"
            >
              {{ $t('requestsAdmin.users.embyChanges.apply', { count: chosen.length }) }}
            </button>
          </footer>
        </div>
      </div>
    </transition>
  </Teleport>
</template>

<script setup>
import { computed, ref, shallowRef, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from 'lucide-vue-next'
import { useConfirm } from '@/composables/useConfirm'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { ACCOUNT_ACTIVE } from '@/constants/portalAdminUsers'
import RuAccountBadges from './RuAccountBadges.vue'
import '@/assets/styles/portal/admin-users-modals.css'

const props = defineProps({
  changes: { type: Array, required: true },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'apply'])

const { t } = useI18n()
const confirm = useConfirm()
const titleId = useId()
const chosen = shallowRef([])
const panelRef = ref(null)
const closeBtnRef = ref(null)
const open = computed(() => props.changes.length > 0)
const reinstalled = computed(() => props.changes.some(change => change.preselected))

watch(
  () => props.changes,
  changes => {
    chosen.value = changes.filter(change => change.preselected)
  },
  { immediate: true },
)

/** An Emby account goes to one member: ticking a second one for it unticks the first. */
function toggle(change) {
  chosen.value = chosen.value.includes(change)
    ? chosen.value.filter(other => other !== change)
    : [...chosen.value.filter(other => other.emby_user_id !== change.emby_user_id), change]
}

const text = (key, params) => t(`requestsAdmin.users.embyChanges.${key}`, params)

/** Today's link, then the Emby account the member would get, or who keeps it. */
function describe({ gone, linked_to: linkedTo, emby_username: emby, shared, holders, releases }) {
  const names = accounts => accounts.map(account => account.username).join(', ')
  if (shared) return [text('shared', { emby, name: names(releases) })]
  return [
    linkedTo ? text('linkedTo', { emby: linkedTo }) : text(gone ? 'gone' : 'none'),
    holders.length ? text('held', { emby, name: names(holders) }) : text('target', { emby }),
  ]
}

function loses({ username, state }) {
  const key = state === ACCOUNT_ACTIVE ? 'releasesActive' : 'releases'
  return t(`requestsAdmin.users.embyLink.${key}`, { name: username })
}

async function apply() {
  const administrators = chosen.value.filter(change => change.administrator)
  if (administrators.length) {
    const ok = await confirm({
      title: text('adminTitle'),
      message: text('adminMessage'),
      items: administrators.map(change => change.username),
      variant: 'danger',
      confirmLabel: text('apply', { count: chosen.value.length }),
    })
    if (!ok) return
  }
  emit(
    'apply',
    chosen.value.map(({ profile_id, emby_user_id }) => ({ profile_id, emby_user_id })),
  )
}

function close() {
  if (props.busy) return
  emit('close')
}

useFocusTrap({
  active: open,
  containerRef: panelRef,
  initialFocusRef: closeBtnRef,
  onEscape: close,
})
</script>
