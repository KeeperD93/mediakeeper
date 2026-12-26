<template>
  <div class="apl">
    <div class="apl-head">
      <p class="apl-hint">{{ $t('portal.admin.polls.hint', { n: POLL_MAX_OPEN }) }}</p>
      <MkButton
        icon="plus"
        class="mk-touch-mobile"
        :disabled="open.length >= POLL_MAX_OPEN"
        @click="openForm(null)"
      >
        {{ $t('portal.admin.polls.create') }}
      </MkButton>
    </div>
    <p v-if="open.length >= POLL_MAX_OPEN" class="apl-note">
      {{ $t('portal.admin.polls.full', { n: POLL_MAX_OPEN }) }}
    </p>

    <p v-if="failed" class="apl-note" role="alert">
      {{ $t('common.apiError.loadFailed') }}
      <MkButton variant="ghost" size="sm" icon="refresh-cw" class="mk-touch-mobile" @click="load()">
        {{ $t('common.retry') }}
      </MkButton>
    </p>
    <p v-else-if="!loaded" class="apl-note">{{ $t('common.loading') }}</p>

    <template v-if="loaded">
      <section :aria-labelledby="`${uid}-open`">
        <h2 :id="`${uid}-open`" ref="titleRef" class="apl-title" tabindex="-1">
          {{ $t('portal.admin.polls.openTitle') }}
        </h2>
        <ul v-if="open.length" class="apl-list">
          <PollRow
            v-for="poll in open"
            :key="poll.id"
            :poll="poll"
            :busy="busyId === poll.id"
            :remove-text="removeText"
            @correct="openForm(poll)"
            @close="closeNow(poll)"
            @remove="removeNow(poll)"
            @changed="load({ keepOlder: true })"
          />
        </ul>
        <MkEmptyState v-else size="sm" :icon="Vote" :title="$t('portal.admin.polls.openEmpty')" />
      </section>

      <section v-if="past.length" :aria-labelledby="`${uid}-past`">
        <h2 :id="`${uid}-past`" class="apl-title">{{ $t('portal.admin.polls.pastTitle') }}</h2>
        <ul class="apl-list">
          <PollRow
            v-for="poll in past"
            :key="poll.id"
            :poll="poll"
            :busy="busyId === poll.id"
            :remove-text="removeText"
            @remove="removeNow(poll)"
            @changed="load({ keepOlder: true })"
          />
        </ul>
        <div v-if="nextCursor" class="apl-more">
          <MkButton variant="ghost" class="mk-touch-mobile" :loading="loading" @click="showMore">
            {{ $t('common.loadMore') }}
          </MkButton>
        </div>
      </section>
    </template>

    <PollForm
      v-if="showForm"
      :poll="corrected"
      :audiences="audiences"
      :error-message="formError"
      :busy="saving"
      @close="showForm = false"
      @submit="save"
    />
  </div>
</template>

<script setup>
import { nextTick, onMounted, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { Vote } from 'lucide-vue-next'

import MkButton from '@/components/common/MkButton.vue'
import MkEmptyState from '@/components/common/MkEmptyState.vue'
import PollForm from '@/components/portal/admin/polls/PollForm.vue'
import PollRow from '@/components/portal/admin/polls/PollRow.vue'
import { useAdminPolls } from '@/composables/portal/useAdminPolls'
import { resolveScopedError } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useRegularRefresh } from '@/composables/useRegularRefresh'
import { useToast } from '@/composables/useToast'
import { POLL_MAX_OPEN, POLL_REFRESH_MS } from '@/constants/polls'
import { TOAST_TYPE } from '@/constants/toast'

const { t } = useI18n()
const { showToast } = useToast()
const confirm = useConfirm()
const uid = useId()

const {
  open,
  past,
  audiences,
  loaded,
  loading,
  failed,
  nextCursor,
  load,
  loadMore,
  createPoll,
  correctPoll,
  closePoll,
  deletePoll,
  removeText,
} = useAdminPolls()

const showForm = ref(false)
// The poll as it was when the form opened: a reading meanwhile changes nothing in it.
const corrected = ref(null)
const formError = ref('')
const saving = ref(false)
const busyId = ref(null)
const titleRef = ref(null)

const refusal = (err, fallbackKey) =>
  resolveScopedError('portal.polls.refused', err.message, fallbackKey)

function openForm(poll) {
  corrected.value = poll
  formError.value = ''
  showForm.value = true
}

/** What was pressed may have left the screen, or be of no use any more: the title takes the focus. */
async function reload(options) {
  await load(options)
  await nextTick()
  const held = document.activeElement
  if (!held || held === document.body || held.disabled) titleRef.value?.focus()
}

async function save(content) {
  formError.value = ''
  saving.value = true
  try {
    if (corrected.value) await correctPoll(corrected.value.id, content)
    else await createPoll(content)
  } catch (err) {
    console.error('[AdminPolls.save]', err)
    // The window stays open, with everything written in it.
    formError.value = refusal(err, 'common.apiError.saveFailed')
    load({ keepOlder: true })
    return
  } finally {
    saving.value = false
  }
  showForm.value = false
  showToast(t(corrected.value ? 'common.saved' : 'portal.admin.polls.created'), TOAST_TYPE.OK)
  await reload({ keepOlder: true })
}

async function act(poll, action, doneKey, failedKey) {
  busyId.value = poll.id
  try {
    await action(poll.id)
    showToast(t(doneKey), TOAST_TYPE.OK)
  } catch (err) {
    console.error('[AdminPolls.act]', err)
    showToast(refusal(err, failedKey), TOAST_TYPE.ERR)
  } finally {
    busyId.value = null
  }
}

async function closeNow(poll) {
  const ok = await confirm({
    variant: 'warn',
    title: t('portal.admin.polls.closeTitle'),
    message: t('portal.admin.polls.closeMessage', { question: poll.question }),
    confirmLabel: t('portal.admin.polls.close'),
  })
  if (!ok) return
  await act(poll, closePoll, 'portal.admin.polls.closed', 'common.apiError.saveFailed')
  await reload()
}

async function removeNow(poll) {
  const ok = await confirm({
    variant: 'danger',
    title: t('portal.admin.polls.deleteTitle'),
    message: t('portal.admin.polls.deleteMessage', { question: poll.question }),
    confirmLabel: t('common.delete'),
  })
  if (!ok) return
  await act(poll, deletePoll, 'portal.admin.polls.deleted', 'common.apiError.deleteFailed')
  await reload({ keepOlder: true })
}

async function showMore() {
  try {
    await loadMore()
  } catch (err) {
    console.error('[AdminPolls.showMore]', err)
    showToast(refusal(err, 'common.apiError.loadFailed'), TOAST_TYPE.ERR)
  }
}

onMounted(() => load())
useRegularRefresh(() => {
  if (!loading.value) load({ keepOlder: true })
}, POLL_REFRESH_MS)
</script>

<style scoped>
.apl {
  max-width: var(--container-default);
  margin-inline: auto;
}
.apl-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}
.apl-hint {
  flex: 1 1 260px;
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-sm);
}
.apl-note {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: var(--space-3) 0 0;
  color: var(--text-muted);
  font-size: var(--text-sm);
}
.apl-title {
  margin: var(--space-6) 0 var(--space-2);
  color: var(--text-primary);
  font-size: var(--text-md);
  font-weight: var(--font-bold);
}
.apl-title:focus {
  outline: none;
}
.apl-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  margin: 0;
  padding: 0;
  list-style: none;
}
.apl-more {
  display: flex;
  justify-content: center;
  margin-top: var(--space-4);
}
</style>
