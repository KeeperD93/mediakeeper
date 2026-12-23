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
            <h2 :id="titleId" class="atl-title">{{ $t('requestsAdmin.users.embyLink.title') }}</h2>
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
          <p :id="questionId" class="ru-import-sub">
            {{ $t('requestsAdmin.users.embyLink.choose', { name: user.display_name }) }}
          </p>

          <div class="atl-body">
            <div v-if="loading" class="ru-loading">{{ $t('common.loading') }}</div>
            <p v-else-if="loadError" class="ru-form-error" role="alert">{{ loadError }}</p>
            <div v-else role="radiogroup" :aria-labelledby="questionId">
              <ul class="ru-import-list">
                <li v-for="account in accounts" :key="account.emby_user_id" class="ru-import-row">
                  <label>
                    <input
                      v-model="chosenId"
                      type="radio"
                      :name="groupName"
                      :value="account.emby_user_id"
                      :disabled="isSettled(account)"
                    />
                    <MkAvatar
                      :src="account.avatar_url"
                      :name="account.username"
                      :size="32"
                      tier="bronze"
                    />
                    <div class="ru-import-info">
                      <span class="ru-import-name">{{ account.username }}</span>
                      <span class="ru-import-meta">
                        <RuUserBadge v-if="account.is_disabled" variant="muted">
                          {{ $t('requestsAdmin.users.drawerEmby.disabledBadge') }}
                        </RuUserBadge>
                        <RuUserBadge v-if="account.current" variant="info">
                          {{ $t('requestsAdmin.users.embyLink.current') }}
                        </RuUserBadge>
                      </span>
                      <span
                        v-for="{ key, other } in whoHas(account)"
                        :key="other.profile_id"
                        class="ru-import-meta"
                      >
                        {{ $t(`requestsAdmin.users.embyLink.${key}`, { name: other.username }) }}
                        <RuAccountBadges :account="other" />
                      </span>
                    </div>
                  </label>
                </li>
              </ul>
            </div>
          </div>

          <footer class="ru-import-footer">
            <button type="button" class="ru-btn ru-btn--ghost" @click="close">
              {{ $t('common.cancel') }}
            </button>
            <button
              type="button"
              class="ru-btn ru-btn--primary"
              :disabled="busy || !chosen"
              @click="submit"
            >
              {{ $t('requestsAdmin.users.embyLink.submit') }}
            </button>
          </footer>
        </div>
      </div>
    </transition>
  </Teleport>
</template>

<script setup>
import { computed, ref, toRef, watch, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from 'lucide-vue-next'
import { resolveScopedError } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { usePortalAdminUsers } from '@/composables/portal/usePortalAdminUsers'
import MkAvatar from '@/components/common/MkAvatar.vue'
import RuAccountBadges from './RuAccountBadges.vue'
import RuUserBadge from './RuUserBadge.vue'
import '@/assets/styles/portal/admin-users-modals.css'

const props = defineProps({
  open: { type: Boolean, default: false },
  user: { type: Object, required: true },
})
const emit = defineEmits(['close', 'linked'])

const { t } = useI18n()
const { showToast } = useToast()
const confirm = useConfirm()
const api = usePortalAdminUsers()

const titleId = useId()
const questionId = useId()
const groupName = useId()
const accounts = ref([])
const chosenId = ref('')
const chosen = computed(() => accounts.value.find(a => a.emby_user_id === chosenId.value))
const loading = ref(false)
const loadError = ref('')
const busy = ref(false)
const panelRef = ref(null)
const closeBtnRef = ref(null)

// Nothing to change on the current link, unless another account shares it.
const isSettled = account => account.current && !account.releases.length

/** The other accounts it opens today, or would. */
const whoHas = ({ current, holders, releases }) => [
  ...holders.map(other => ({ key: 'heldBy', other })),
  ...releases.map(other => ({ key: current ? 'sharedWith' : 'linkedTo', other })),
]

const reason = code => resolveScopedError('requestsAdmin.users.errors', code, 'common.error')

let latest = 0

async function load() {
  // An older answer, another member's perhaps, must not win.
  const request = ++latest
  accounts.value = []
  loadError.value = ''
  loading.value = true
  try {
    const res = await api.fetchEmbyAccounts(props.user.id)
    if (request !== latest) return
    if (res.error) loadError.value = reason(res.error)
    else accounts.value = res.items
  } catch (e) {
    console.error('[RuEmbyLinkModal.load]', e)
    if (request === latest) loadError.value = reason(e.message)
  } finally {
    if (request === latest) loading.value = false
  }
}

// The drawer may move on to the next member under the open window.
watch(
  () => props.open && props.user.id,
  shown => {
    if (!shown) return
    chosenId.value = ''
    load()
  },
)

function consequences(account) {
  const text = (key, params) => t(`requestsAdmin.users.embyLink.${key}`, params)
  const lines = [text('opens')]
  if (props.user.administrator) {
    lines.push(text('administrator', { name: props.user.display_name }))
  }
  const { account_active: inService, emby_user_id: linkedTo } = props.user
  if (inService && linkedTo && linkedTo !== account.emby_user_id) lines.push(text('signsOut'))
  for (const { username, enters_by_link: signedOut } of [...account.holders, ...account.releases]) {
    lines.push(text(signedOut ? 'releasesActive' : 'releases', { name: username }))
  }
  return lines
}

async function submit() {
  const account = chosen.value
  const { id: profileId } = props.user
  const touched = [props.user, ...account.holders, ...account.releases]
  const ok = await confirm({
    title: t('requestsAdmin.users.embyLink.title'),
    message: t('requestsAdmin.users.embyLink.confirm', {
      name: props.user.display_name,
      emby: account.username,
    }),
    items: consequences(account),
    variant: touched.some(who => who.administrator) ? 'danger' : 'warn',
    confirmLabel: t('requestsAdmin.users.embyLink.submit'),
  })
  if (!ok) return
  busy.value = true
  try {
    const res = await api.linkEmbyAccounts(
      [{ profile_id: profileId, emby_user_id: account.emby_user_id }],
      account.holders.map(holder => holder.profile_id),
    )
    const error = res.error || res.refused[0]?.error
    if (error) {
      showToast(reason(error), TOAST_TYPE.ERR)
      // Something changed since the list was read: who has it now, perhaps.
      await load()
      return
    }
    showToast(t('requestsAdmin.users.toasts.embyLinked'), TOAST_TYPE.OK)
    emit('linked')
  } catch (e) {
    console.error('[RuEmbyLinkModal.submit]', e)
    showToast(reason(e.message), TOAST_TYPE.ERR)
  } finally {
    busy.value = false
  }
}

function close() {
  if (busy.value) return
  emit('close')
}

useFocusTrap({
  active: toRef(props, 'open'),
  containerRef: panelRef,
  initialFocusRef: closeBtnRef,
  onEscape: close,
})
</script>
