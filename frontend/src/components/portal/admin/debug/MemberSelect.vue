<template>
  <select v-model="userId" class="pt-debug-select mk-select-chevron" :aria-label="label">
    <option :value="null" :disabled="required">{{ emptyLabel }}</option>
    <option v-for="user in users" :key="user.user_id" :value="user.user_id">
      {{ optionLabel(user) }}
    </option>
  </select>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { USER_ROLE } from '@/constants/auth'
import { localizedNumber } from '@/utils/localizedNumber'

defineProps({
  users: { type: Array, required: true },
  /** What a screen reader calls it, where no text beside it does. */
  label: { type: String, default: null },
  emptyLabel: { type: String, default: '—' },
  /** Once a member is chosen, another one can be, but not nobody. */
  required: { type: Boolean, default: false },
})
const userId = defineModel({ type: Number, default: null })

const { t } = useI18n()

function optionLabel(user) {
  return [
    user.display_name,
    // A name the server made up says nothing of who it is.
    user.username && user.username !== user.display_name && `@${user.username}`,
    user.role === USER_ROLE.ADMIN && t('common.administrator'),
    t('portal.admin.debug.level', { n: user.level }),
    t('portal.admin.debug.xp', { n: localizedNumber(user.xp) }),
  ]
    .filter(Boolean)
    .join(' · ')
}
</script>

<!-- Styles live in assets/styles/portal/admin-debug.css, under the .pt-debug root of the page. -->
