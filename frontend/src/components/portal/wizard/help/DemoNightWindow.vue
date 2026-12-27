<template>
  <div class="wzh-pv-dialog wzh-pv-dialog--list">
    <p class="wzh-pv-mh">
      {{ $t('portal.mkEvents.create.title') }}
      <span class="wzh-pv-close"><X :size="14" /></span>
    </p>
    <div class="wzh-pv-lf-b">
      <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.kind') }}</span>
      <p class="wzh-pv-lfp">
        <span :class="{ 'is-on': !isPublic }">🔒 {{ $t('portal.mkEvents.create.private') }}</span>
        <span :class="{ 'is-on': isPublic, 'wzh-prs': press === DEMO_PRESS.KIND }">
          🌍 {{ $t('portal.mkEvents.create.public') }}
          <MousePointer2 v-if="press === DEMO_PRESS.KIND" class="wzh-cur" :size="22" />
        </span>
      </p>
      <slot />
    </div>
    <div class="wzh-pv-mf">
      <span class="wzh-pv-lfb">{{ $t('common.cancel') }}</span>
      <span class="wzh-pv-lfb wzh-pv-lfb--pri" :class="{ 'wzh-prs': press === DEMO_PRESS.SUBMIT }">
        {{ $t('portal.mkEvents.create.submit') }}
        <MousePointer2 v-if="press === DEMO_PRESS.SUBMIT" class="wzh-cur" :size="22" />
      </span>
    </div>
  </div>
</template>

<script setup>
// The « Créer un événement » window, reduced: who may come, then the fields of the view.
import { computed } from 'vue'
import { MousePointer2, X } from 'lucide-vue-next'
import { EVENT_KIND } from '@/constants/events'
import { DEMO_PRESS } from '@/constants/portalWizardHelp'

const props = defineProps({
  kind: { type: String, default: EVENT_KIND.PUBLIC },
  press: { type: String, default: DEMO_PRESS.NONE },
})

const isPublic = computed(() => props.kind === EVENT_KIND.PUBLIC)
</script>
