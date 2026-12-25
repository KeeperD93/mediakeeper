<template>
  <div class="apa">
    <p v-if="!items && !failed" class="apa-note">{{ $t('common.loading') }}</p>
    <ul
      v-if="items"
      ref="listRef"
      class="apa-list"
      tabindex="-1"
      :aria-label="$t('portal.polls.answersTo', { label })"
    >
      <!-- Two answers may read the same: their place is all that tells them apart. -->
      <li v-for="(item, index) in items" :key="index" class="apa-row">
        <span class="apa-said">
          <span v-if="'name' in item" class="apa-name">
            {{ item.name ?? $t('portal.polls.deletedAccount') }}
          </span>
          <span v-if="item.text" class="apa-text" dir="auto">{{ item.text }}</span>
        </span>
        <MkButton
          v-if="item.text"
          variant="icon"
          size="sm"
          icon="trash-2"
          class="mk-touch-mobile"
          :aria-label="$t('portal.admin.polls.removeText')"
          :disabled="removing"
          @click="remove(item.text)"
        />
      </li>
    </ul>
    <p v-if="failed" class="apa-note" role="alert">
      {{ $t('common.apiError.loadFailed') }}
      <MkButton
        variant="ghost"
        size="sm"
        icon="refresh-cw"
        class="mk-touch-mobile"
        @click="items ? loadMore() : load()"
      >
        {{ $t('common.retry') }}
      </MkButton>
    </p>
    <MkButton
      v-else-if="hasMore"
      variant="ghost"
      size="sm"
      class="mk-touch-mobile"
      :loading="loading"
      @click="loadMore"
    >
      {{ $t('common.loadMore') }}
    </MkButton>
  </div>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import MkButton from '@/components/common/MkButton.vue'
import { usePollAnswers } from '@/composables/portal/usePollAnswers'
import { resolveScopedError } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

const props = defineProps({
  pollId: { type: Number, required: true },
  pick: { type: Number, required: true },
  /** How many chose this answer: the list follows when it moves. */
  votes: { type: Number, required: true },
  label: { type: String, required: true },
  removeText: { type: Function, required: true },
})
const emit = defineEmits(['changed'])

const { t } = useI18n()
const confirm = useConfirm()
const { showToast } = useToast()
const { items, loading, failed, hasMore, load, loadMore, refresh } = usePollAnswers(
  props.pollId,
  props.pick,
)
const removing = ref(false)
const listRef = ref(null)

async function remove(text) {
  const ok = await confirm({
    variant: 'danger',
    title: t('portal.admin.polls.removeTextTitle'),
    message: t('portal.admin.polls.removeTextMessage'),
    items: [text],
    confirmLabel: t('common.delete'),
  })
  if (!ok) return
  removing.value = true
  try {
    await props.removeText(props.pollId, text)
    showToast(t('portal.admin.polls.textRemoved'), TOAST_TYPE.OK)
  } catch (err) {
    console.error('[PollAnswerList.remove]', err)
    showToast(
      resolveScopedError('portal.polls.refused', err.message, 'common.apiError.deleteFailed'),
      TOAST_TYPE.ERR,
    )
  } finally {
    removing.value = false
  }
  emit('changed')
  await load()
  // The button pressed left with its text.
  listRef.value?.focus()
}

onMounted(load)
watch(() => props.votes, refresh)
</script>

<style scoped>
.apa-list:focus {
  outline: none;
}
.apa-list {
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: 0;
  list-style: none;
}
.apa-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3);
  padding-block: var(--space-2);
  color: var(--text-primary);
  font-size: var(--text-sm);
}
.apa-row + .apa-row {
  border-top: var(--border-width-thin) solid var(--border-default);
}
.apa-said {
  display: flex;
  flex-direction: column;
  gap: var(--space-half);
  min-width: 0;
}
.apa-name {
  font-weight: var(--font-medium);
  overflow-wrap: anywhere;
}
.apa-text {
  color: var(--text-secondary);
  white-space: pre-line;
  overflow-wrap: anywhere;
}
.apa-note {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-sm);
}
</style>
