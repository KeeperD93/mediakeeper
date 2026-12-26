<template>
  <Teleport to="body">
    <div class="pt-popup-overlay pt-admin-popup" @click.self="close">
      <div
        ref="panelRef"
        class="pt-popup"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="`${uid}-heading`"
        tabindex="-1"
      >
        <div class="pt-popup-header">
          <h2 :id="`${uid}-heading`">
            {{ $t(poll ? 'portal.admin.polls.correctTitle' : 'portal.admin.polls.create') }}
          </h2>
          <button
            class="pt-popup-close"
            type="button"
            :aria-label="$t('common.close')"
            :disabled="busy"
            @click="close"
          >
            <X :size="14" />
          </button>
        </div>

        <div class="pt-popup-body">
          <label class="pt-field-label" :for="`${uid}-question`">
            {{ $t('portal.admin.polls.question') }}
          </label>
          <textarea
            :id="`${uid}-question`"
            v-model="form.question"
            class="pt-input"
            rows="2"
            :maxlength="POLL_QUESTION_MAX"
          />
          <label class="pt-field-label" :for="`${uid}-description`">
            {{ $t('portal.admin.polls.description') }}
          </label>
          <textarea
            :id="`${uid}-description`"
            v-model="form.description"
            class="pt-input"
            rows="2"
            :maxlength="POLL_DESCRIPTION_MAX"
          />

          <fieldset v-if="!poll" class="apf-kinds">
            <legend class="pt-field-label">{{ $t('portal.admin.polls.kind') }}</legend>
            <label class="pt-check-row">
              <input v-model="form.written" type="radio" :name="`${uid}-kind`" :value="false" />
              <span>{{ $t('portal.admin.polls.kindChoice') }}</span>
            </label>
            <label class="pt-check-row">
              <input v-model="form.written" type="radio" :name="`${uid}-kind`" :value="true" />
              <span>{{ $t('portal.admin.polls.kindWritten') }}</span>
            </label>
          </fieldset>

          <template v-if="!form.written">
            <PollOptionsField v-model="form.options" />
            <label class="pt-check-row">
              <input v-model="form.multiple" type="checkbox" />
              <span>{{ $t('portal.admin.polls.multiple') }}</span>
            </label>
            <label class="pt-check-row">
              <input v-model="form.other" type="checkbox" />
              <span>{{ $t('portal.admin.polls.addOther') }}</span>
            </label>
          </template>

          <PollSettingsFields v-if="!poll" v-model="form" :audiences="audiences" />

          <section class="apf-preview" :aria-labelledby="`${uid}-preview`">
            <h3 :id="`${uid}-preview`" class="apf-preview-title">
              {{ $t('portal.admin.polls.toldBefore') }}
            </h3>
            <p>{{ privacyText(previewed, t) }}</p>
            <p v-if="rewardKey">{{ $t(rewardKey, { xp: PORTAL_XP_RATES.POLL_ANSWER }) }}</p>
          </section>
          <p v-if="!rewardKey" class="apf-hint">{{ $t('portal.admin.polls.noXp') }}</p>
          <p class="apf-hint">
            {{ $t(poll ? 'portal.admin.polls.correctHint' : 'portal.admin.polls.createHint') }}
          </p>
        </div>

        <!-- Out of the scrolled part: a refusal is seen wherever the form stands. -->
        <p v-if="errorMessage" class="apf-error" role="alert">{{ errorMessage }}</p>
        <div class="pt-popup-footer">
          <button type="button" class="pt-btn mk-touch-mobile" :disabled="busy" @click="close">
            {{ $t('common.cancel') }}
          </button>
          <button
            type="button"
            class="pt-btn pt-btn--primary mk-touch-mobile"
            :disabled="busy || !canSend"
            @click="$emit('submit', content)"
          >
            {{ $t(poll ? 'common.save' : 'portal.admin.polls.launch') }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from 'lucide-vue-next'

import PollOptionsField from '@/components/portal/admin/polls/PollOptionsField.vue'
import PollSettingsFields from '@/components/portal/admin/polls/PollSettingsFields.vue'
import { useConfirm } from '@/composables/useConfirm'
import { useFocusTrap } from '@/composables/useFocusTrap'
import {
  POLL_AUDIENCE,
  POLL_DESCRIPTION_MAX,
  POLL_MIN_OPTIONS,
  POLL_QUESTION_MAX,
} from '@/constants/polls'
import { PORTAL_XP_RATES } from '@/constants/portal'
import { contentOf, formOf } from '@/utils/portal/pollForm'
import { privacyText } from '@/utils/portal/polls'
import '@/assets/styles/portal/admin-popup.css'

const props = defineProps({
  /** The poll to correct, null for a new one. */
  poll: { type: Object, default: null },
  /** How many accounts each audience holds. */
  audiences: { type: Object, required: true },
  errorMessage: { type: String, default: '' },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'submit'])

const { t } = useI18n()
const confirm = useConfirm()
const uid = useId()
const panelRef = ref(null)

const form = ref(formOf(props.poll))
const content = computed(() => contentOf(form.value, props.poll))
const asOpened = JSON.stringify(content.value)

const canSend = computed(
  () =>
    content.value.question !== '' &&
    (form.value.written || content.value.options.length >= POLL_MIN_OPTIONS),
)

// What the members will read is worded from the poll itself, settings included.
const previewed = computed(() => ({
  ...props.poll,
  ...content.value,
  options: form.value.written ? [] : ['…'],
}))
const rewardKey = computed(() => {
  const { audience, names_visible: named } = previewed.value
  if (audience !== POLL_AUDIENCE.EVERYONE) return ''
  return named ? 'portal.polls.reward.atOnce' : 'portal.polls.reward.atEnd'
})

async function close() {
  if (props.busy) return
  if (JSON.stringify(content.value) !== asOpened) {
    const ok = await confirm({
      variant: 'warn',
      title: t('portal.admin.polls.leaveTitle'),
      message: t('portal.admin.polls.leaveMessage'),
      confirmLabel: t('portal.admin.polls.leave'),
      cancelLabel: t('portal.admin.polls.stay'),
    })
    if (!ok) return
  }
  emit('close')
}

useFocusTrap({ active: ref(true), containerRef: panelRef, onEscape: close })
</script>

<style scoped>
.apf-kinds {
  margin: var(--space-3) 0 0;
  padding: 0;
  border: none;
}
.apf-preview {
  margin-top: var(--space-4);
  padding: var(--space-3);
  border: var(--border-width-thin) solid var(--border);
  border-radius: var(--radius-btn);
  background: var(--surface-2);
  color: var(--text-secondary);
  font-size: var(--text-sm);
}
.apf-preview-title {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-xs);
  font-weight: var(--font-bold);
}
.apf-preview p {
  margin: var(--space-2) 0 0;
}
.apf-hint {
  margin: var(--space-3) 0 0;
  color: var(--text-muted);
  font-size: var(--text-xs);
}
.apf-error {
  margin: var(--space-3) var(--space-6);
  padding: var(--space-2) var(--space-3);
  border: var(--border-width) solid rgb(var(--color-error-rgb), 0.4);
  border-radius: var(--radius-sm);
  background: rgb(var(--color-error-rgb), 0.15);
  color: var(--color-error-soft);
  font-size: var(--text-sm);
}
</style>
