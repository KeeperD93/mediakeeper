<template>
  <p v-if="missing.length" class="fm-missing" role="status">
    <TriangleAlert :size="16" aria-hidden="true" />
    <span>
      <b>{{ $t('fileManager.missing.title') }}</b>
      {{ sentence }}
    </span>
    <MkButton variant="ghost" size="sm" @click="copyList">
      {{ $t(copied ? 'common.copied' : 'fileManager.missing.copy') }}
    </MkButton>
  </p>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { TriangleAlert } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import { useCopy } from '@/composables/useCopy'
import { useFileManager } from '@/composables/file-manager/useFileManager'

/** Beyond, the numbers would fill the page: how many there are says enough. */
const SHOWN_MAX = 12

const { proposal, files } = useFileManager()
const { t } = useI18n()
const { copied, copy } = useCopy()

// One file alone says nothing of the rest of its season.
const missing = computed(() => {
  const titles = proposal.value?.titles ?? []
  return titles.length === 1 && files.value.length > 1 ? titles[0].missing : []
})
const areOneSeason = computed(() => new Set(missing.value.map(one => one.season)).size === 1)
const code = one => `S${String(one.season).padStart(2, '0')}E${String(one.number).padStart(2, '0')}`
const sentence = computed(() => {
  const n = missing.value.length
  if (n > SHOWN_MAX) return t('fileManager.missing.many', { n })
  const numbers = missing.value.map(one => (areOneSeason.value ? one.number : code(one))).join(', ')
  return t('fileManager.missing.episodes', { numbers }, n)
})
const copyList = () =>
  copy(missing.value.map(one => [code(one), one.name].filter(Boolean).join(' - ')).join('\n'))
</script>

<style scoped>
.fm-missing {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  margin: 0;
  padding: var(--space-2) var(--space-4);
  background: rgb(var(--color-warning-rgb), 0.1);
  border-radius: var(--radius-card);
}

.fm-missing > svg {
  flex: none;
  color: var(--color-warning);
}

.fm-missing span {
  flex: 1;
}
</style>
