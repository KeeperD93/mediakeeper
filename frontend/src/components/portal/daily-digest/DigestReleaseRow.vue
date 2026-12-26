<template>
  <div :class="look.item">
    <button
      type="button"
      :class="look.row"
      :aria-expanded="open ? 'true' : 'false'"
      @click="$emit('toggle')"
    >
      <span
        v-if="view.isNew"
        class="dd-new-mini"
        role="img"
        :aria-label="$t('portal.dailyDigest.news.new')"
      />
      <span class="dd-badge dd-badge--release">{{ $t('portal.dailyDigest.release.badge') }}</span>
      <span :class="look.title">
        {{
          $t(
            'portal.dailyDigest.release.line',
            { version: view.version, n: view.totalLabel },
            view.total,
          )
        }}
      </span>
      <span :class="look.when">{{ view.date }}</span>
      <span v-if="!compact" class="dd-chev" :class="{ 'dd-chev--up': open }">
        <ChevronDown :size="16" aria-hidden="true" />
      </span>
    </button>
    <div v-if="open" :class="look.body">
      <DigestReleaseGroups :groups="view.groups" />
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { ChevronDown } from 'lucide-vue-next'
import DigestReleaseGroups from './DigestReleaseGroups.vue'
import '@/assets/styles/portal/daily-digest-news.css'
import '@/assets/styles/portal/daily-digest-compact-news.css'
import '@/assets/styles/portal/daily-digest-release-list.css'

const props = defineProps({
  // The new Portal version, as releaseView draws it.
  view: { type: Object, required: true },
  open: { type: Boolean, default: false },
  // A line of the compact view's list box, without the chevron.
  compact: { type: Boolean, default: false },
})
defineEmits(['toggle'])

const look = computed(() =>
  props.compact
    ? {
        item: 'dd-release-row',
        row: 'ddc-row ddc-row-item',
        title: 'ddc-row-title',
        when: 'ddc-when',
        body: 'ddc-rowbody',
      }
    : {
        item: ['dd-more-item dd-more-item--release', { 'dd-more-item--open': props.open }],
        row: 'dd-more-row',
        title: 'dd-more-title',
        when: 'dd-more-date',
        body: 'dd-more-body',
      },
)
</script>
