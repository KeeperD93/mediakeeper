<template>
  <div class="pmaint-root">
    <div class="pmaint-card">
      <HardHat :size="96" :stroke-width="1.5" class="pmaint-icon" />
      <h1 class="pmaint-title">{{ $t('portal.maintenance.title') }}</h1>
      <p v-if="loaded" class="pmaint-text">{{ text }}</p>
      <p v-else class="pmaint-text pmaint-text--placeholder">&nbsp;</p>
    </div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { HardHat } from 'lucide-vue-next'
import { useMaintenance } from '@/composables/portal/useMaintenance'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'

const ASK_AGAIN_MS = 30_000
const VISIT_AGAIN_MS = 5 * 60 * 1000

const { t } = useI18n()
const router = useRouter()
const { fetchMaintenanceState } = useMaintenance()
const { isPortalAuth, refreshAuthOlderThan } = usePortalAuth()

const text = ref('')
const loaded = ref(false)

let timer = null

async function ask() {
  const state = await fetchMaintenanceState({ force: true })
  if (!state.enabled && !state.unsure) router.replace('/portal')
  text.value = state.text || t('portal.maintenance.defaultText')
  loaded.value = true
  // Waiting is a visit too: nothing else here moves the end of the session.
  if (isPortalAuth.value) refreshAuthOlderThan(VISIT_AGAIN_MS)
}

onMounted(() => {
  ask()
  timer = setInterval(ask, ASK_AGAIN_MS)
})
onBeforeUnmount(() => clearInterval(timer))
</script>

<style scoped>
.pmaint-root {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 2rem 1rem;
  background: var(--portal-bg-primary);
}
.pmaint-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 1.25rem;
  max-width: 540px;
}
.pmaint-icon {
  color: var(--portal-color-warning);
}
.pmaint-title {
  font-size: var(--portal-text-2xl);
  font-weight: var(--portal-font-bold);
  color: var(--text-primary);
  margin: 0;
}
.pmaint-text {
  font-size: var(--portal-text-base);
  color: var(--text-primary);
  line-height: 1.5;
  margin: 0;
  white-space: pre-line;
}
.pmaint-text--placeholder {
  min-height: 1.5em;
}
</style>
