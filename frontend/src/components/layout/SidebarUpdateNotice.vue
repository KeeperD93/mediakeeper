<template>
  <a
    v-if="releaseHref"
    :href="releaseHref"
    target="_blank"
    rel="noopener noreferrer"
    class="sb-update"
    :class="{ 'sb-update--new': seen !== version, 'sb-update--icon': collapsed }"
    :title="label"
    :aria-label="label"
    @click="markSeen"
    @auxclick.middle="markSeen"
  >
    <CircleArrowUp :size="20" :stroke-width="2" class="sb-update-icon" aria-hidden="true" />
    <span v-if="!collapsed" class="sb-update-text">
      <strong>{{ t('sidebar.updateAvailable') }}</strong>
      <span>{{ t('sidebar.updateAvailableVersion', { version }) }}</span>
    </span>
  </a>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { CircleArrowUp } from 'lucide-vue-next'
import { useUpdateCheck } from '@/composables/useUpdateCheck'
import { STORAGE_KEYS } from '@/constants/storage'
import { safeHref } from '@/utils/safeUrl'

defineProps({ collapsed: Boolean })

const { t } = useI18n()
const { status, load } = useUpdateCheck()

const version = computed(() => status.value?.latest_version)
const releaseHref = computed(() =>
  status.value?.update_available ? safeHref(status.value.release_url) : null,
)
const label = computed(() => t('sidebar.updateAvailableTitle', { version: version.value }))

// Once its notes are opened, the card stays but no longer moves, until the next version.
const seen = ref(localStorage.getItem(STORAGE_KEYS.UPDATE_SEEN))

function markSeen() {
  seen.value = version.value
  localStorage.setItem(STORAGE_KEYS.UPDATE_SEEN, version.value)
}

onMounted(load)
</script>

<style scoped>
.sb-update {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--space-2-5);
  min-height: var(--touch-target);
  margin-bottom: var(--space-2);
  padding: var(--space-2) var(--space-3);
  overflow: hidden;
  border-radius: var(--radius-btn);
  background: linear-gradient(135deg, var(--accent-500), var(--accent-700));
  box-shadow: 0 4px 16px rgb(var(--accent-rgb), 0.35);
  color: var(--color-on-accent);
  text-decoration: none;
  transition: box-shadow var(--duration-base) var(--ease-default);
}
.sb-update--icon {
  justify-content: center;
  padding: var(--space-2) 0;
}
/* Above the gleam, which slides behind the words. */
.sb-update-icon,
.sb-update-text {
  position: relative;
  flex-shrink: 0;
}
.sb-update-text {
  display: flex;
  flex-shrink: 1;
  flex-direction: column;
  min-width: 0;
  font-size: var(--text-2xs);
  line-height: var(--lh-compact);
}
.sb-update-text strong {
  font-size: var(--text-sm);
  font-weight: var(--font-bold);
}
.sb-update--new {
  animation: sb-update-in var(--duration-slower) var(--ease-out) both;
}
.sb-update--new::before {
  position: absolute;
  inset: 0;
  background: linear-gradient(
    105deg,
    transparent 35%,
    rgb(var(--text-primary-rgb), 0.38) 50%,
    transparent 65%
  );
  content: '';
  transform: translateX(-110%);
  animation: sb-update-gleam 5s ease-in-out 1s infinite;
}
.sb-update:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-ring-offset);
}
@media (hover: hover) {
  .sb-update:hover {
    box-shadow: 0 4px 20px rgb(var(--accent-rgb), 0.7);
  }
}
@keyframes sb-update-in {
  from {
    opacity: 0;
    transform: translateY(var(--space-6));
  }
}
@keyframes sb-update-gleam {
  28%,
  100% {
    transform: translateX(110%);
  }
}
@media (prefers-reduced-motion: reduce) {
  .sb-update {
    transition: none;
  }
  .sb-update--new,
  .sb-update--new::before {
    animation: none;
  }
}
</style>
