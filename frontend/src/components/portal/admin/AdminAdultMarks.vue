<template>
  <div ref="wrapRef" class="aam-wrap">
    <p class="aam-intro">{{ t('portal.admin.adultMarks.intro') }}</p>

    <TabStrip :model-value="tab" :tabs="tabs" @update:model-value="switchTab" />

    <p v-if="loading" class="aam-state">{{ t('common.loading') }}</p>
    <div v-else-if="loadFailed" class="aam-state">
      <p>{{ t('portal.admin.adultMarks.loadError') }}</p>
      <MkButton variant="ghost" icon="refresh-cw" class="mk-touch-mobile" @click="load">
        {{ t('portal.admin.adultMarks.retry') }}
      </MkButton>
    </div>
    <MkEmptyState v-else-if="!marks.length" :icon="ShieldCheck" :title="emptyLabel" size="sm" />

    <ul v-else class="aam-list">
      <AdultMarkRow
        v-for="(mark, index) in marks"
        :key="mark.id"
        :mark="mark"
        :busy="isBusy(mark.id)"
        @decide="status => onDecide(mark, status, index)"
      />
    </ul>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ShieldCheck } from 'lucide-vue-next'
import MkButton from '@/components/common/MkButton.vue'
import MkEmptyState from '@/components/common/MkEmptyState.vue'
import TabStrip from '@/components/common/TabStrip.vue'
import AdultMarkRow from '@/components/portal/admin/AdultMarkRow.vue'
import { useAdultMarks } from '@/composables/useAdultMarks'
import { ADULT_MARKS_REVIEW_EVENT, ADULT_MARK_STATUS } from '@/constants/adultMarks'

const { t } = useI18n()
const { tab, marks, loading, loadFailed, isBusy, load, switchTab, reviewPending, decide } =
  useAdultMarks()

const LABEL_KEYS = {
  [ADULT_MARK_STATUS.PENDING]: { tab: 'tabPending', empty: 'emptyPending' },
  [ADULT_MARK_STATUS.CONFIRMED]: { tab: 'tabConfirmed', empty: 'emptyConfirmed' },
  [ADULT_MARK_STATUS.REJECTED]: { tab: 'tabRejected', empty: 'emptyRejected' },
}

const tabs = computed(() =>
  Object.entries(LABEL_KEYS).map(([id, keys]) => ({
    id,
    label: t(`portal.admin.adultMarks.${keys.tab}`),
    // How many wait is what matters; the other two are archives.
    badge: id === ADULT_MARK_STATUS.PENDING && id === tab.value ? marks.value.length || null : null,
  })),
)
const emptyLabel = computed(() => t(`portal.admin.adultMarks.${LABEL_KEYS[tab.value].empty}`))

// The row decided on leaves the list, and the focus with it: the next row takes it,
// or the tab once the list is empty.
const wrapRef = ref(null)
async function onDecide(mark, status, index) {
  await decide(mark, status)
  await nextTick()
  if (marks.value.some(m => m.id === mark.id) || document.activeElement !== document.body) return
  const rows = wrapRef.value.querySelectorAll('.amr-row')
  const next = rows[Math.min(index, rows.length - 1)]?.querySelector('button')
  const place = next ?? wrapRef.value.querySelector('[role="tab"][aria-selected="true"]')
  place.focus()
}

onMounted(() => {
  load()
  window.addEventListener(ADULT_MARKS_REVIEW_EVENT, reviewPending)
})
onUnmounted(() => window.removeEventListener(ADULT_MARKS_REVIEW_EVENT, reviewPending))
</script>

<style scoped>
.aam-wrap {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.aam-intro {
  max-width: 70ch;
  margin-bottom: var(--space-4);
  font-size: var(--text-sm);
  line-height: var(--lh-normal);
  color: var(--text-muted);
}
.aam-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-8) var(--space-4);
  font-size: var(--text-sm);
  color: var(--text-muted);
  text-align: center;
}
.aam-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
</style>
