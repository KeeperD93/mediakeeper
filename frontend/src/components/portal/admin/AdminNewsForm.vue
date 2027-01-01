<template>
  <Teleport to="body">
    <div class="pt-popup-overlay pt-admin-popup">
      <div
        ref="panelRef"
        class="pt-popup pt-popup--md"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="`${uid}-form-title`"
        tabindex="-1"
      >
        <div class="pt-popup-header">
          <h2 :id="`${uid}-form-title`">{{ formTitle }}</h2>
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
          <NewsDraftNotice
            v-if="found"
            :saved-at="found.savedAt"
            :outdated="outdated"
            :editing="Boolean(editingId)"
            @restart="onRestart"
          />
          <label class="pt-field-label" :for="`${uid}-title`">
            {{ $t('portal.news.titleLabel') }}
          </label>
          <input :id="`${uid}-title`" v-model="form.title" class="pt-input" maxlength="300" />
          <label class="pt-field-label" :for="`${uid}-content`">
            {{ $t('portal.news.content') }}
          </label>
          <textarea
            :id="`${uid}-content`"
            v-model="form.content"
            class="pt-input"
            rows="5"
            maxlength="10000"
          />
          <label class="pt-field-label" :for="`${uid}-type`">
            {{ $t('portal.news.typeLabel') }}
          </label>
          <select
            :id="`${uid}-type`"
            v-model="form.type"
            class="pt-news-type mk-select-chevron mk-touch-mobile"
          >
            <option v-for="type in types" :key="type" :value="type">
              {{ $t(`portal.news.types.${type}`) }}
            </option>
          </select>
          <label class="pt-field-label" :for="`${uid}-image`">
            {{ $t('portal.admin.news.imageUrlLabel') }}
          </label>
          <input
            :id="`${uid}-image`"
            v-model="form.image_url"
            class="pt-input"
            maxlength="500"
            inputmode="url"
            :aria-describedby="`${uid}-image-hint`"
          />
          <p :id="`${uid}-image-hint`" class="pt-field-hint">
            {{ $t('portal.admin.news.imageUrlHint') }}
          </p>
          <div v-if="previewUrl" class="pt-image-preview">
            <img v-if="!previewFailed" :src="previewUrl" alt="" @error="previewFailed = true" />
            <span v-else>{{ $t('portal.admin.news.imagePreviewFailed') }}</span>
          </div>
          <label class="pt-field-label" :for="`${uid}-start`">
            {{ $t('portal.admin.news.startAtLabel') }}
          </label>
          <input
            :id="`${uid}-start`"
            v-model="form.start_at"
            type="datetime-local"
            class="pt-input"
          />
          <label class="pt-field-label" :for="`${uid}-end`">
            {{ $t('portal.admin.news.endAtLabel') }}
          </label>
          <input :id="`${uid}-end`" v-model="form.end_at" type="datetime-local" class="pt-input" />
          <PopupSwitch v-model="form.pinned" :label="$t('portal.admin.news.pinnedLabel')" />
        </div>
        <!-- Out of the scrolled part: a refusal is seen wherever the form stands. -->
        <p v-if="errorMessage" class="pt-form-error" role="alert">{{ errorMessage }}</p>
        <div class="pt-popup-footer">
          <p v-if="draftStatus" class="pt-draft-status">{{ draftStatus }}</p>
          <button type="button" class="pt-btn mk-touch-mobile" :disabled="busy" @click="close">
            {{ $t('common.cancel') }}
          </button>
          <button
            type="button"
            class="pt-btn pt-btn--primary mk-touch-mobile"
            :disabled="busy || !form.title.trim()"
            @click="$emit('submit', payloadOf(form))"
          >
            {{ submitLabel }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { reactive, computed, nextTick, onUnmounted, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from 'lucide-vue-next'

import NewsDraftNotice from '@/components/portal/admin/NewsDraftNotice.vue'
import PopupSwitch from '@/components/portal/admin/PopupSwitch.vue'
import { useNewsDraft } from '@/composables/portal/useNewsDraft'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { NEWS_TYPE } from '@/constants/dailyDigest'
import { localizedTime } from '@/utils/datetime'
import { formOf, payloadOf } from '@/utils/portal/newsForm'
import '@/assets/styles/portal/admin-popup.css'

// Mounted while open: what it opens on never changes underneath.
const props = defineProps({
  initial: { type: Object, default: null },
  editingId: { type: [Number, null], default: null },
  // The server's reason for turning the last save down, worded by the parent.
  errorMessage: { type: String, default: '' },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'submit'])

const { t } = useI18n()

// An address is typed or pasted character by character: a short wait keeps the
// browser from fetching a dozen half-written URLs.
const PREVIEW_DEBOUNCE_MS = 400

const uid = useId()
const panelRef = ref(null)
const types = Object.values(NEWS_TYPE)
const form = reactive(formOf(props.initial))
const { found, outdated, savedAt, refused, forget, restart } = useNewsDraft({
  form,
  newsId: props.editingId,
  version: props.initial?.updated_at ?? null,
})
const previewUrl = ref('')
const previewFailed = ref(false)
let previewTimer = null

const formTitle = computed(() =>
  props.editingId ? t('portal.admin.news.editMode') : t('portal.admin.createNews'),
)
const submitLabel = computed(() =>
  props.editingId ? t('portal.admin.news.editSave') : t('common.save'),
)

const draftStatus = computed(() => {
  if (refused.value) return t('portal.admin.news.draft.refused')
  if (!savedAt.value) return ''
  const time = localizedTime(new Date(savedAt.value), { hour: '2-digit', minute: '2-digit' })
  return t('portal.admin.news.draft.saved', { time })
})

watch(
  () => form.image_url,
  value => {
    clearTimeout(previewTimer)
    previewFailed.value = false
    const next = value.trim()
    if (!next) {
      previewUrl.value = ''
      return
    }
    previewTimer = setTimeout(() => {
      previewUrl.value = next
    }, PREVIEW_DEBOUNCE_MS)
  },
  { immediate: true },
)

onUnmounted(() => clearTimeout(previewTimer))

function close() {
  if (props.busy) return
  emit('close')
}

async function onRestart() {
  restart()
  // The button that was pressed is gone: the keyboard stays in the window.
  await nextTick()
  panelRef.value.focus()
}

// The parent says when it is published: a refusal keeps the draft.
defineExpose({ forgetDraft: forget })

useFocusTrap({ active: ref(true), containerRef: panelRef, onEscape: close })
</script>

<style scoped>
.pt-popup--md {
  max-width: 500px;
}
/* With .mk-select-chevron, which owns the arrow and the right padding: longhands only. */
.pt-news-type {
  width: 100%;
  padding-block: 0.5rem;
  padding-left: 0.75rem;
  background-color: var(--bg-tertiary);
  border: 1px solid var(--border);
  border-radius: var(--radius-input);
  color: var(--text-primary);
  font-size: var(--text-sm);
}
.pt-form-error {
  background: rgb(var(--color-error-rgb), 0.15);
  border: 1px solid rgb(var(--color-error-rgb), 0.4);
  border-radius: var(--radius-sm);
  color: var(--color-error-soft);
  font-size: var(--text-sm);
  margin: var(--space-3) var(--space-6) 0;
  padding: var(--space-2) var(--space-3);
}
.pt-popup-footer {
  flex-wrap: wrap;
}
.pt-draft-status {
  flex: 1 1 100%;
  align-self: center;
  color: var(--text-muted);
  font-size: var(--text-xs);
}
@media (min-width: 640px) {
  .pt-draft-status {
    flex-basis: 0;
  }
}
.pt-field-hint {
  color: var(--text-muted);
  font-size: var(--text-xs);
  margin-top: var(--space-1);
}
.pt-image-preview {
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  aspect-ratio: var(--aspect-banner);
  margin-top: var(--space-2);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-tertiary);
  color: var(--text-muted);
  font-size: var(--text-xs);
  text-align: center;
}
.pt-image-preview img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
</style>
