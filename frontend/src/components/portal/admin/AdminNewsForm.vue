<template>
  <Teleport to="body">
    <div class="pt-popup-overlay pt-admin-popup">
      <div
        ref="panelRef"
        class="pt-popup pt-news-form"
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
        <NewsPreview v-if="preview.item.value" class="pt-popup-body" :item="preview.item.value" />
        <!-- Hidden and not removed: the editor keeps its steps to undo. -->
        <div v-show="!preview.item.value" class="pt-popup-body">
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
          <span :id="`${uid}-content`" class="pt-field-label">
            {{ $t('portal.news.content') }}
          </span>
          <RichTextEditor v-model="form.content" short :labelledby="`${uid}-content`" />
          <p class="pt-field-count" :class="{ 'pt-field-count--over': tooLong }">{{ count }}</p>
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
          <NewsImageField v-model="form.image_url" />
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
          <input
            :id="`${uid}-end`"
            v-model="form.end_at"
            type="datetime-local"
            class="pt-input"
            :aria-describedby="`${uid}-end-hint`"
          />
          <p :id="`${uid}-end-hint`" class="pt-field-hint">
            {{ $t('portal.admin.news.endAtHint') }}
          </p>
          <PopupSwitch v-model="form.pinned" :label="$t('portal.admin.news.pinnedLabel')" />
          <PopupSwitch
            v-model="form.reactions_enabled"
            :label="$t('portal.admin.news.reactionsLabel')"
          />
        </div>
        <!-- Out of the scrolled part: a refusal is seen wherever the form stands. -->
        <p v-if="refusal" class="pt-form-error" role="alert">{{ refusal }}</p>
        <div class="pt-popup-footer">
          <p v-if="draftStatus" class="pt-draft-status">{{ draftStatus }}</p>
          <button type="button" class="pt-btn mk-touch-mobile" :disabled="busy" @click="close">
            {{ $t('common.cancel') }}
          </button>
          <button
            type="button"
            class="pt-btn mk-touch-mobile"
            :disabled="tooLong"
            :aria-disabled="preview.loading.value"
            @click="togglePreview"
          >
            {{ $t(`portal.admin.news.preview.${preview.item.value ? 'back' : 'open'}`) }}
          </button>
          <button
            type="button"
            class="pt-btn pt-btn--primary mk-touch-mobile"
            :disabled="tooLong || !form.title.trim()"
            :aria-disabled="busy"
            @click="submit"
          >
            {{ submitLabel }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { reactive, computed, nextTick, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from 'lucide-vue-next'

import RichTextEditor from '@/components/common/rich-text/RichTextEditor.vue'
import NewsDraftNotice from '@/components/portal/admin/NewsDraftNotice.vue'
import NewsImageField from '@/components/portal/admin/NewsImageField.vue'
import NewsPreview from '@/components/portal/admin/NewsPreview.vue'
import PopupSwitch from '@/components/portal/admin/PopupSwitch.vue'
import { useNewsDraft } from '@/composables/portal/useNewsDraft'
import { useNewsPreview } from '@/composables/portal/useNewsPreview'
import { useFocusTrap } from '@/composables/useFocusTrap'
import { NEWS_HTML_MAX, NEWS_TEXT_MAX, NEWS_TYPE } from '@/constants/dailyDigest'
import { localizedTime } from '@/utils/datetime'
import { localizedNumber } from '@/utils/localizedNumber'
import { textLength } from '@/utils/portal/newsContent'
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

const uid = useId()
const panelRef = ref(null)
const types = Object.values(NEWS_TYPE)
const form = reactive(formOf(props.initial))
const { found, outdated, savedAt, refused, forget, restart } = useNewsDraft({
  form,
  newsId: props.editingId,
  version: props.initial?.updated_at ?? null,
})
const preview = useNewsPreview(form, props.initial?.created_at)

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

const length = computed(() => textLength(form.content))
const tooHeavy = computed(() => form.content.length > NEWS_HTML_MAX)
const tooLong = computed(() => length.value > NEWS_TEXT_MAX || tooHeavy.value)
const count = computed(() =>
  tooHeavy.value
    ? t('portal.admin.news.tooHeavy')
    : t('portal.admin.news.count', {
        n: localizedNumber(length.value),
        max: localizedNumber(NEWS_TEXT_MAX),
      }),
)
const refusal = computed(() => preview.error.value || props.errorMessage)

function togglePreview() {
  if (preview.item.value) preview.close()
  else preview.open()
}

// Both buttons stay focusable while the server answers: greyed out, they would lose the keyboard.
function submit() {
  if (props.busy) return
  preview.error.value = ''
  emit('submit', payloadOf(form))
}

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
/* Wide enough for the toolbar of the text on one line, and for the preview. */
.pt-admin-popup .pt-news-form {
  max-width: 820px;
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
.pt-field-hint,
.pt-field-count {
  margin-top: var(--space-1);
  color: var(--text-muted);
  font-size: var(--text-xs);
}
.pt-field-count {
  text-align: right;
}
.pt-field-count--over {
  color: var(--color-error);
}
</style>
