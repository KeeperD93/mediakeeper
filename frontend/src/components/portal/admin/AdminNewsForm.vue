<template>
  <Teleport to="body">
    <div class="pt-popup-overlay" @click.self="close">
      <div class="pt-popup pt-popup--md">
        <div class="pt-popup-header">
          <h2>{{ formTitle }}</h2>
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
          <label>{{ $t('portal.news.titleLabel') }}</label>
          <input v-model="form.title" class="pt-input" maxlength="300" />
          <label>{{ $t('portal.news.content') }}</label>
          <textarea v-model="form.content" class="pt-input" rows="5" maxlength="10000" />
          <label>{{ $t('portal.news.typeLabel') }}</label>
          <select v-model="form.type" class="pt-input">
            <option v-for="type in types" :key="type" :value="type">
              {{ $t(`portal.news.types.${type}`) }}
            </option>
          </select>
          <label>{{ $t('portal.admin.news.imageUrlLabel') }}</label>
          <input v-model="form.image_url" class="pt-input" maxlength="500" inputmode="url" />
          <p class="pt-field-hint">{{ $t('portal.admin.news.imageUrlHint') }}</p>
          <div v-if="previewUrl" class="pt-image-preview">
            <img v-if="!previewFailed" :src="previewUrl" alt="" @error="previewFailed = true" />
            <span v-else>{{ $t('portal.admin.news.imagePreviewFailed') }}</span>
          </div>
          <label>{{ $t('portal.admin.news.startAtLabel') }}</label>
          <input v-model="form.start_at" type="datetime-local" class="pt-input" />
          <label>{{ $t('portal.admin.news.endAtLabel') }}</label>
          <input v-model="form.end_at" type="datetime-local" class="pt-input" />
          <label class="pt-check-row">
            <input v-model="form.pinned" type="checkbox" />
            <span>{{ $t('portal.admin.news.pinnedLabel') }}</span>
          </label>
          <p v-if="errorMessage" class="pt-form-error" role="alert">{{ errorMessage }}</p>
        </div>
        <div class="pt-popup-footer">
          <button
            class="pt-btn pt-btn--primary"
            :disabled="busy || !form.title.trim()"
            @click="onSubmit"
          >
            {{ submitLabel }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { reactive, computed, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from 'lucide-vue-next'

import { NEWS_TYPE } from '@/constants/dailyDigest'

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

const types = Object.values(NEWS_TYPE)
const form = reactive({
  title: '',
  content: '',
  type: NEWS_TYPE.ANNOUNCEMENT,
  image_url: '',
  pinned: false,
  start_at: '',
  end_at: '',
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

function toLocalInput(value) {
  if (!value) return ''
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return ''
  const pad = n => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function toIso(value) {
  if (!value) return null
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? null : d.toISOString()
}

function hydrate(source) {
  form.title = source?.title || ''
  form.content = source?.content || ''
  form.type = source?.type || NEWS_TYPE.ANNOUNCEMENT
  form.image_url = source?.image_url || ''
  form.pinned = Boolean(source?.pinned)
  form.start_at = toLocalInput(source?.start_at)
  form.end_at = toLocalInput(source?.end_at)
}

watch(() => props.initial, hydrate, { immediate: true })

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

function onSubmit() {
  emit('submit', {
    title: form.title,
    content: form.content,
    type: form.type,
    image_url: form.image_url.trim() || null,
    pinned: form.pinned,
    start_at: toIso(form.start_at),
    end_at: toIso(form.end_at),
  })
}
</script>

<style scoped>
.pt-popup-overlay {
  position: fixed;
  inset: 0;
  z-index: 9000;
  background: var(--overlay-backdrop);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
}
.pt-popup {
  background: var(--bg-secondary);
  border-radius: var(--radius-card);
  border: 1px solid var(--border);
  width: 100%;
  display: flex;
  flex-direction: column;
}
.pt-popup--md {
  max-width: 500px;
}
.pt-popup-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 1rem 1.5rem;
  border-bottom: 1px solid var(--border);
}
.pt-popup-header h2 {
  font-size: var(--text-md);
  font-weight: var(--font-bold);
  color: var(--text-primary);
}
.pt-popup-close {
  background: none;
  border: none;
  color: var(--text-muted);
  font-size: var(--text-md);
  cursor: pointer;
}
.pt-popup-close:disabled {
  opacity: var(--opacity-disabled);
  cursor: default;
}
.pt-form-error {
  background: rgb(var(--color-error-rgb), 0.15);
  border: 1px solid rgb(var(--color-error-rgb), 0.4);
  border-radius: var(--radius-sm);
  color: var(--color-error-soft);
  font-size: var(--text-sm);
  margin-top: var(--space-3);
  padding: var(--space-2) var(--space-3);
}
.pt-popup-body {
  padding: 1rem 1.5rem;
}
.pt-popup-body label {
  display: block;
  font-size: var(--text-sm);
  color: var(--text-muted);
  margin: 0.75rem 0 0.25rem;
}
/* Beats ``.pt-popup-body label`` (block, muted) without !important. */
.pt-popup-body .pt-check-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0.75rem 0 0;
  min-height: var(--touch-target);
  color: var(--text-primary);
  cursor: pointer;
}
@media (min-width: 768px) {
  .pt-popup-body .pt-check-row {
    min-height: auto;
  }
}
.pt-field-hint {
  color: var(--text-faint);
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
.pt-input {
  width: 100%;
  background: var(--bg-tertiary);
  border: 1px solid var(--border);
  border-radius: var(--radius-input);
  color: var(--text-primary);
  padding: 0.5rem 0.75rem;
  font-size: var(--text-sm);
}
.pt-popup-footer {
  padding: 1rem 1.5rem;
  border-top: 1px solid var(--border);
  text-align: right;
}
.pt-btn {
  padding: 0.45rem 1rem;
  border-radius: var(--radius-btn);
  border: none;
  font-weight: var(--font-medium);
  cursor: pointer;
  font-size: var(--text-sm);
}
.pt-btn--primary {
  background: var(--accent);
  color: var(--text-primary);
}
.pt-btn:disabled {
  opacity: var(--opacity-disabled);
  cursor: default;
}
</style>
