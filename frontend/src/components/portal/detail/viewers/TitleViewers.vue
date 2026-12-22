<template>
  <button v-if="shown" type="button" class="tvp" aria-haspopup="dialog" @click="open = true">
    <template v-if="finishers.length">
      <span>{{ t('portal.detail.viewers.seenBy') }}</span>
      <span class="sr-only">{{ counted('people', finishers.length) }}</span>
      <span class="tvp-avatars" aria-hidden="true">
        <MkAvatar
          v-for="viewer in finishers.slice(0, MAX_FACES)"
          :key="viewer.user_id"
          class="tvp-avatar"
          :src="viewer.avatar_url"
          :name="viewer.display_name"
          :size="30"
          :tier="viewer.tier"
        />
      </span>
      <span v-if="finishers.length > MAX_FACES" class="tvp-more" aria-hidden="true">
        +{{ localizedNumber(finishers.length - MAX_FACES) }}
      </span>
    </template>
    <template v-else>
      <Eye :size="14" aria-hidden="true" />
      {{ viewers.length ? counted('startedBy', viewers.length) : t('portal.detail.viewers.title') }}
    </template>
  </button>

  <TitleViewersWindow
    v-if="open"
    :media="media"
    :viewers="viewers"
    :episodes-available="episodesAvailable"
    :loading="loading"
    :failed="failed"
    @retry="load(media)"
    @close="open = false"
  />
</template>

<script setup>
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Eye } from 'lucide-vue-next'
import MkAvatar from '@/components/common/MkAvatar.vue'
import TitleViewersWindow from '@/components/portal/detail/viewers/TitleViewersWindow.vue'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useTitleViewers } from '@/composables/portal/useTitleViewers'
import { USER_ROLE } from '@/constants/auth'
import { localizedNumber } from '@/utils/localizedNumber'

const props = defineProps({
  media: { type: Object, required: true },
})

// Faces shown before « +N ».
const MAX_FACES = 5

const { t } = useI18n()
const { profile } = usePortalAuth()
const { viewers, finishers, episodesAvailable, loading, failed, load } = useTitleViewers()

const open = ref(false)

const counted = (key, count) =>
  t(`portal.detail.viewers.${key}`, { n: localizedNumber(count) }, count)

// Nothing for a member, while it loads, or when nobody started the title. A failure
// keeps a way in, where it is told and tried again; what is there once stays, since the
// keyboard may be on it.
const shown = ref(false)
watch([viewers, failed], () => {
  if (viewers.value.length || failed.value) shown.value = true
})

watch(
  () => profile.value?.role === USER_ROLE.ADMIN,
  isAdmin => {
    if (isAdmin) load(props.media)
  },
  { immediate: true },
)
</script>

<style scoped>
/* A dark pill of its own: the picture behind can be bright. */
.tvp {
  position: relative; /* holds its sr-only text */
  display: inline-flex;
  align-items: center;
  gap: var(--portal-space-2);
  min-height: var(--portal-touch-target);
  padding: var(--portal-space-1) var(--portal-space-3);
  border: var(--portal-border-width) solid var(--portal-border-strong);
  border-radius: var(--portal-radius-pill);
  background: var(--portal-panel-bg);
  color: var(--portal-text-body);
  font: inherit;
  font-size: var(--portal-text-xs);
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.tvp:focus-visible {
  outline: var(--portal-focus-ring);
  outline-offset: var(--portal-focus-ring-offset);
}
@media (hover: hover) {
  .tvp:hover {
    border-color: var(--portal-accent-400);
    color: var(--portal-text-primary);
  }
}
/* Bottom right of the banner, where it has room; under the buttons on a phone. */
@media (min-width: 768px) {
  .tvp {
    margin-left: auto;
  }
}
.tvp-avatars {
  display: inline-flex;
}
.tvp .tvp-avatar {
  background: var(--portal-chrome-bg);
}
.tvp-avatar + .tvp-avatar {
  margin-left: calc(-1 * var(--portal-space-2));
}
.tvp-more {
  font-weight: var(--portal-font-bold);
}
</style>
