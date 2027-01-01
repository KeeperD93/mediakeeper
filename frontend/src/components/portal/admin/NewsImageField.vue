<template>
  <div>
    <label class="pt-field-label" :for="uid">
      {{ $t('portal.admin.news.imageUrlLabel') }}
    </label>
    <div class="pt-image-address">
      <input
        :id="uid"
        v-model="address"
        class="pt-input"
        maxlength="500"
        inputmode="url"
        :aria-describedby="`${uid}-hint`"
      />
    </div>
    <p :id="`${uid}-hint`" class="pt-field-hint">
      {{ $t('portal.admin.news.imageUrlHint') }}
    </p>
    <div v-if="previewUrl" class="pt-image-preview">
      <img v-if="!previewFailed" :src="previewUrl" alt="" @error="previewFailed = true" />
      <span v-else>{{ $t('portal.admin.news.imagePreviewFailed') }}</span>
    </div>
  </div>
</template>

<script setup>
import { onUnmounted, ref, useId, watch } from 'vue'

// An address is typed or pasted character by character: a short wait keeps the
// browser from fetching a dozen half-written URLs.
const PREVIEW_DEBOUNCE_MS = 400

const address = defineModel({ type: String, required: true })
const uid = useId()
const previewUrl = ref('')
const previewFailed = ref(false)
let previewTimer = null

watch(
  address,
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
</script>

<style scoped>
/* One line, for a button to stand next to the address. */
.pt-image-address {
  display: flex;
  gap: var(--space-2);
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
