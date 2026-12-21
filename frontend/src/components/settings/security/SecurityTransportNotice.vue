<template>
  <section v-if="inTheClear" class="sec-block sec-transport" role="alert">
    <header class="sec-hd">
      <h3>{{ t('settings.security.transportTitle') }}</h3>
    </header>
    <p class="sec-transport-text">{{ t('settings.security.transportBody') }}</p>
    <p class="sec-transport-text">{{ t('settings.security.transportMode') }}</p>
    <a class="sec-transport-link" :href="TLS_GUIDE_URL" target="_blank" rel="noopener">
      {{ t('settings.security.transportGuide') }}
    </a>
  </section>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { SECURE_SCHEME, TLS_GUIDE_URL } from '@/constants/security'

const props = defineProps({
  // Null until the state is read; the notice stays away rather than guess.
  transport: { type: Object, default: null },
})

const { t } = useI18n()

// The scheme the server settled on, so a proxy that terminated TLS reads as secure.
// Never keyed on the cookie flag: forcing it marks the cookie Secure over plain HTTP.
const inTheClear = computed(
  () => !!props.transport?.scheme && props.transport.scheme !== SECURE_SCHEME,
)
</script>
