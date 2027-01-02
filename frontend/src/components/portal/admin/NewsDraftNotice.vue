<template>
  <div class="pt-draft" role="status">
    <p>{{ $t('portal.admin.news.draft.found', { date }) }}</p>
    <p v-if="outdated" class="pt-draft-outdated">{{ $t('portal.admin.news.draft.outdated') }}</p>
    <button type="button" class="pt-btn mk-touch-mobile" @click="erase">
      {{ $t(editing ? 'portal.admin.news.draft.restartEdit' : 'portal.admin.news.draft.restart') }}
    </button>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useConfirm } from '@/composables/useConfirm'
import { localizedDateTime } from '@/utils/datetime'

const props = defineProps({
  /** When the draft was last written, in milliseconds. */
  savedAt: { type: Number, required: true },
  /** The item was saved again after the draft was started. */
  outdated: { type: Boolean, default: false },
  editing: { type: Boolean, default: false },
})
const emit = defineEmits(['restart'])

const { t } = useI18n()
const confirm = useConfirm()
const date = computed(() =>
  localizedDateTime(new Date(props.savedAt), { dateStyle: 'long', timeStyle: 'short' }),
)

async function erase() {
  const ok = await confirm({
    variant: 'warn',
    title: t('portal.admin.news.draft.eraseTitle'),
    message: t('portal.admin.news.draft.eraseMessage'),
    confirmLabel: t('portal.admin.news.draft.erase'),
    cancelLabel: t('portal.admin.news.draft.keep'),
  })
  if (ok) emit('restart')
}
</script>

<style scoped>
.pt-draft {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2) var(--space-3);
  padding: var(--space-2) var(--space-3);
  border: var(--border-width) solid rgb(var(--color-info-rgb), 0.4);
  border-radius: var(--radius-sm);
  background: rgb(var(--color-info-rgb), 0.12);
  color: var(--text-primary);
  font-size: var(--text-sm);
}
.pt-draft-outdated {
  flex-basis: 100%;
  color: var(--color-warning);
}
</style>
