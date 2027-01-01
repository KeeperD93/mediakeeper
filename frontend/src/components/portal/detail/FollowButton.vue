<template>
  <button
    v-if="offered"
    type="button"
    class="vmd2-btn vmd2-btn--ghost fwb"
    :class="{ 'fwb--on': followed }"
    :title="followed ? $t(`${scope}.stop`) : null"
    :aria-disabled="saving || null"
    @click="toggle"
  >
    <component :is="followed ? BellRing : BellPlus" :size="16" aria-hidden="true" />
    {{ $t(followed ? `${scope}.followed` : `${scope}.follow`) }}
  </button>
</template>

<script setup>
import { computed, ref } from 'vue'
import { BellPlus, BellRing } from 'lucide-vue-next'
import { useFollows } from '@/composables/portal/useFollows'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { isTv } from '@/constants/media'

const props = defineProps({
  media: { type: Object, required: true },
  inLibrary: { type: Boolean, default: false },
})

const { profile } = usePortalAuth()
const { setFollowed } = useFollows()

const followed = ref(!!props.media.followed)
const saving = ref(false)
const scope = computed(() => `portal.follows.${props.media.media_type}`)

// A film already out, or already here, is nothing to wait for. What is kept can be let go
// whatever happened since.
const offered = computed(() => {
  if (followed.value) return true
  if (props.media.is_adult && profile.value?.hide_adult !== false) return false
  return isTv(props.media) || (!!props.media.to_come && !props.inLibrary)
})

async function toggle() {
  if (saving.value) return
  saving.value = true
  followed.value = await setFollowed(props.media, !followed.value)
  saving.value = false
}
</script>

<style scoped>
.fwb {
  -webkit-tap-highlight-color: transparent;
}
.fwb--on {
  background: rgb(var(--portal-accent-rgb), 0.45);
  border-color: var(--portal-accent-400);
}
.fwb:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
</style>
