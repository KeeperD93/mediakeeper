<template>
  <div class="pt-settings-card">
    <h3 class="pt-settings-section-title">{{ $t('portal.settings.identity.section') }}</h3>

    <!-- Avatar — the rank card's tier ring, with the frame being chosen. -->
    <div class="pt-settings-avatar-block">
      <div class="pt-settings-avatar-preview gc-avatar-zone">
        <AvatarFrame :size="88" :effect="avatarEffect" reserve>
          <div class="gc-avatar-ring">
            <div class="gc-avatar-inner">
              <MkAvatar
                :name="form.display_name || ''"
                :src="avatarPreviewUrl || null"
                :size="88"
                class="gc-avatar-mk"
              />
            </div>
          </div>
        </AvatarFrame>
      </div>
      <div class="pt-settings-avatar-actions">
        <span class="pt-settings-hint">
          {{
            profileData?.avatar_is_custom
              ? $t('portal.settings.identity.avatarOverride')
              : $t('portal.settings.identity.avatarEmby')
          }}
        </span>
        <div class="pt-settings-avatar-buttons">
          <button type="button" class="pt-settings-btn" :disabled="uploading" @click="triggerFile">
            <Upload :size="14" />
            {{
              profileData?.avatar_is_custom
                ? $t('portal.settings.identity.avatarReplace')
                : $t('portal.settings.identity.avatarUpload')
            }}
          </button>
          <button
            v-if="profileData?.avatar_is_custom"
            type="button"
            class="pt-settings-btn pt-settings-btn--danger"
            :disabled="uploading"
            @click="onDelete"
          >
            <Trash2 :size="14" />
            {{ $t('portal.settings.identity.avatarRemove') }}
          </button>
        </div>
        <p class="pt-settings-hint">{{ $t('portal.settings.identity.avatarSavedNow') }}</p>
        <p class="pt-settings-hint">{{ $t('portal.settings.identity.avatarHint') }}</p>
        <input
          ref="fileRef"
          type="file"
          accept="image/png,image/jpeg,image/webp,image/gif"
          class="pt-settings-file-input"
          @change="onFile"
        />
      </div>
    </div>

    <!-- ─── Username ──────────────────────────────────────────── -->
    <div class="pt-settings-row">
      <label class="pt-settings-label" for="pt-set-username">
        {{ $t('portal.settings.identity.usernameLabel') }}
      </label>
      <div class="pt-settings-uname-row">
        <input
          id="pt-set-username"
          ref="usernameRef"
          :value="form.display_name"
          class="pt-settings-input"
          maxlength="50"
          autocomplete="off"
          :disabled="usernameLockedHard"
          :aria-describedby="`${usernameHintId} ${signInWarningId}`"
          @input="onUsernameInput($event.target.value)"
        />
        <span v-if="unameFlag.show" class="pt-settings-uname-flag" :class="unameFlag.cls">
          {{ unameFlag.text }}
        </span>
      </div>

      <div>
        <!-- Always there: a screen reader only announces what changes inside it. -->
        <div
          :id="signInWarningId"
          ref="signInWarningRef"
          class="pt-settings-signin"
          aria-live="polite"
        >
          <p v-if="exposesSignInName" class="pt-settings-signin-warning">
            {{ $t(SIGN_IN_NAME_WARNING) }}
          </p>
        </div>
        <p :id="usernameHintId" class="pt-settings-hint">
          {{
            usernameLockedHard
              ? $t('portal.settings.identity.usernameLocked', { date: lockedUntilFormatted })
              : $t('portal.settings.identity.usernameHint')
          }}
        </p>
      </div>

      <div v-if="usernameCheck.suggestions.length" class="pt-settings-uname-suggestions">
        <span class="pt-settings-hint">
          {{ $t('portal.settings.identity.usernameTakenSuggestion') }}
        </span>
        <button
          v-for="s in usernameCheck.suggestions"
          :key="s"
          type="button"
          class="pt-settings-uname-chip"
          @click="pickSuggestion(s)"
        >
          {{ s }}
        </button>
      </div>
    </div>

    <!-- ─── Bio ───────────────────────────────────────────────── -->
    <div class="pt-settings-row">
      <label class="pt-settings-label" for="pt-set-bio">
        {{ $t('portal.settings.identity.bioLabel') }}
      </label>
      <textarea
        id="pt-set-bio"
        :value="form.bio"
        class="pt-settings-textarea"
        :placeholder="$t('portal.settings.identity.bioPlaceholder')"
        maxlength="500"
        rows="4"
        @input="updateField('bio', $event.target.value)"
      />
      <span class="pt-settings-counter">
        {{
          $t('portal.settings.identity.bioCounter', {
            used: (form.bio || '').length,
            max: 500,
          })
        }}
      </span>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Trash2, Upload } from 'lucide-vue-next'

import MkAvatar from '@/components/common/MkAvatar.vue'
import AvatarFrame from '@/components/portal/common/AvatarFrame.vue'
import { resolveScopedError } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { DISPLAY_NAME_FLAGS, SIGN_IN_NAME_WARNING } from '@/constants/displayName'
import { AVATAR_MAX_BYTES } from '@/constants/portalOnboarding'
import { TOAST_TYPE } from '@/constants/toast'

const props = defineProps({
  form: { type: Object, required: true },
  profileData: { type: Object, default: null },
  usernameState: { type: Object, default: () => ({}) },
  usernameCheck: { type: Object, default: () => ({}) },
  uploadAvatar: { type: Function, required: true },
  deleteCustomAvatar: { type: Function, required: true },
  checkUsername: { type: Function, required: true },
})
const emit = defineEmits(['avatar-changed', 'update-field'])

const { t, locale } = useI18n()
const { showToast } = useToast()

const usernameHintId = useId()
const signInWarningId = useId()
const usernameRef = ref(null)
const signInWarningRef = ref(null)
const fileRef = ref(null)
const uploading = ref(false)
const lastUploadedUrl = ref(null)

// The frame being chosen, else the saved one; AvatarFrame ignores one not unlockable.
const avatarEffect = computed(
  () => props.form?.avatar_effect ?? props.profileData?.avatar_effect ?? null,
)

const usernameLockedHard = computed(() => {
  return !!props.usernameState?.locked && !props.usernameState?.must_set
})

const exposesSignInName = computed(
  () => !usernameLockedHard.value && !!props.usernameCheck.exposesSignInName,
)

// While it is typed, not when the page opens on a name chosen before.
watch(
  exposesSignInName,
  shown => {
    if (shown && document.activeElement === usernameRef.value) {
      signInWarningRef.value.scrollIntoView({ block: 'nearest' })
    }
  },
  { flush: 'post' },
)

const lockedUntilFormatted = computed(() => {
  const iso = props.usernameState?.locked_until
  if (!iso) return ''
  try {
    return new Date(iso).toLocaleDateString(locale.value, {
      year: 'numeric',
      month: 'long',
      day: 'numeric',
    })
  } catch {
    return ''
  }
})

const avatarPreviewUrl = computed(() => {
  return lastUploadedUrl.value || props.profileData?.avatar_url || null
})

const unameFlag = computed(() => {
  const c = props.usernameCheck
  if (c.pending) {
    return {
      show: true,
      cls: 'pt-settings-uname-flag--warn',
      text: t('portal.settings.forceUsername.checking'),
    }
  }
  const flag = DISPLAY_NAME_FLAGS[c.reason]
  if (!flag) return { show: false }
  return {
    show: true,
    cls: `pt-settings-uname-flag--${flag.tone}`,
    text: t(flag.key, { days: props.usernameState?.lock_days || 180 }),
  }
})

function updateField(key, value) {
  emit('update-field', key, value)
}

function onUsernameInput(value) {
  updateField('display_name', value)
  props.checkUsername(value)
}

function pickSuggestion(s) {
  updateField('display_name', s)
  props.checkUsername(s)
}

function triggerFile() {
  fileRef.value?.click()
}

async function onFile(e) {
  const file = e.target?.files?.[0]
  if (!file) return
  uploading.value = true
  try {
    // Sent, it would come back as a bare 413, which does not say the size allowed.
    if (file.size > AVATAR_MAX_BYTES) throw new Error('avatar_too_large')
    const res = await props.uploadAvatar(file)
    if (res?.avatar_url) {
      lastUploadedUrl.value = res.avatar_url
      emit('avatar-changed', res)
      showToast(t('portal.settings.save.saved'), TOAST_TYPE.OK)
    }
  } catch (err) {
    // A bare 413 comes from a proxy whose own limit is below the server's.
    const code = err?.message === 'http_413' ? 'avatar_too_large_to_send' : err?.message
    showToast(
      resolveScopedError(
        'portal.settings.identity.avatarErrors',
        code,
        'portal.settings.save.error',
      ),
      TOAST_TYPE.ERR,
    )
  } finally {
    uploading.value = false
    if (fileRef.value) fileRef.value.value = ''
  }
}

async function onDelete() {
  uploading.value = true
  try {
    const res = await props.deleteCustomAvatar()
    lastUploadedUrl.value = null
    emit('avatar-changed', res)
    showToast(t('portal.settings.save.saved'), TOAST_TYPE.OK)
  } catch {
    showToast(t('portal.settings.save.error'), TOAST_TYPE.ERR)
  } finally {
    uploading.value = false
  }
}
</script>

<style scoped>
.pt-settings-file-input {
  display: none;
}
/* The save bar, two lines high on a phone, and the tab bar cover the bottom of the page. */
.pt-settings-signin {
  scroll-margin-bottom: calc(var(--portal-bottom-nav-space) + 3 * var(--portal-touch-target));
}
.pt-settings-signin-warning {
  margin: 0 0 var(--portal-space-1);
  font-size: var(--portal-text-sm);
  font-weight: var(--portal-font-medium);
  color: var(--portal-color-warning-light);
}
</style>
