<template>
  <section
    :class="compact ? 'ddc-box' : 'dd-more-news dd-release-line'"
    :aria-label="$t('portal.dailyDigest.release.section')"
  >
    <DigestReleaseRow :view="view" :open="isOpen" :compact="compact" @toggle="toggle" />
  </section>
</template>

<script setup>
import { computed, ref } from 'vue'
import { releaseView } from '@/utils/portal/dailyDigest'
import DigestReleaseRow from './DigestReleaseRow.vue'

// The new Portal version on a line of its own: a poll follows, without news to head them.
const props = defineProps({
  release: { type: Object, required: true },
  compact: { type: Boolean, default: false },
})
const emit = defineEmits(['open'])

const view = computed(() => releaseView(props.release))
const isOpen = ref(false)

function toggle() {
  isOpen.value = !isOpen.value
  if (isOpen.value) emit('open')
}
</script>
