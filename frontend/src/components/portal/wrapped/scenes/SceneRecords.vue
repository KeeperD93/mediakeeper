<template>
  <SceneFrame :title="title">
    <dl class="sr">
      <div
        v-for="(record, i) in records"
        :key="record.key"
        class="sr-record yst-glass yst-rise"
        :style="{ '--i': i + 1 }"
      >
        <dt>{{ record.label }}</dt>
        <dd class="yst-number">{{ record.value }}</dd>
      </div>
    </dl>
  </SceneFrame>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import SceneFrame from '@/components/portal/wrapped/scenes/SceneFrame.vue'
import { useYearWords } from '@/composables/portal/useYearWords'
import { recordsOf } from '@/utils/portal/yearRecords'

const props = defineProps({
  title: { type: String, required: true },
  review: { type: Object, required: true },
})

const { t } = useI18n()
const words = useYearWords()
const records = computed(() => recordsOf(props.review, t, words))
</script>

<style scoped>
.sr {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--portal-space-3);
  margin: var(--portal-space-5) 0 0;
}
.sr-record {
  display: flex;
  flex-direction: column-reverse;
  justify-content: flex-end;
  min-width: 0;
  padding: var(--portal-space-3);
  text-align: left;
}
.sr-record dt {
  margin-top: var(--portal-space-1);
  font-size: var(--portal-text-base);
  line-height: var(--portal-lh-compact);
  color: var(--portal-year-ink-soft);
  overflow-wrap: anywhere;
}
.sr-record dd {
  margin: 0;
  font-size: clamp(22px, 4.6vw, 38px);
}
@media (max-width: 767px) {
  .sr-record:last-child:nth-child(odd) {
    grid-column: 1 / -1;
  }
}
@media (min-width: 768px) {
  .sr {
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  }
  .sr-record {
    padding: var(--portal-space-5) var(--portal-space-4);
  }
}
@media (max-height: 620px) {
  .sr {
    gap: var(--portal-space-2);
    margin-top: var(--portal-space-2);
  }
  .sr-record {
    padding: var(--portal-space-2-5) var(--portal-space-3-5);
  }
}
</style>
