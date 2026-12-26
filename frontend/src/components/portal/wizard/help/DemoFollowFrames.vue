<template>
  <!-- 1. The page of a series: « Suivre ». -->
  <div class="wzh-frame" :class="shown(0)">
    <DemoTopBar :initial="initial" />
    <DemoTitleSheet :title="DEMO_TITLE.SERIES" follow :press="DEMO_PRESS.FOLLOW" />
  </div>

  <!-- 2. Followed: the button says so, the toast too. -->
  <div class="wzh-frame" :class="shown(1)">
    <DemoTopBar :initial="initial" />
    <DemoTitleSheet :title="DEMO_TITLE.SERIES" follow followed />
    <div class="wzh-pv-toast wzh-tst">
      <span class="wzh-pv-toast-ic"><Check :size="16" :stroke-width="2.4" /></span>
      <span class="wzh-pv-toast-bar" />
      <p>{{ $t('portal.follows.tv.started', { title: series }) }}</p>
    </div>
  </div>

  <!-- 3. The page of a film to come: « Me prévenir à la sortie ». -->
  <div class="wzh-frame" :class="shown(2)">
    <DemoTopBar :initial="initial" />
    <DemoTitleSheet :title="DEMO_TITLE.COMING" follow :press="DEMO_PRESS.FOLLOW" />
  </div>

  <!-- 4. The bell, on the day. -->
  <div class="wzh-frame" :class="shown(3)">
    <div class="wzh-pv-art" />
    <DemoTopBar clear bell-on :tab="DEMO_TAB.HOME" :initial="initial" />
    <div class="wzh-pv-drop wzh-pv-drop--bell">
      <p class="wzh-pv-drop-h">{{ $t('portal.notifications.title') }}</p>
      <p v-for="line in bell" :key="line" class="wzh-pv-bl">
        <BellRing :size="16" />
        <span>{{ line }}</span>
      </p>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { BellRing, Check } from 'lucide-vue-next'
import DemoTitleSheet from './DemoTitleSheet.vue'
import DemoTopBar from './DemoTopBar.vue'
import { DEMO_PRESS, DEMO_TAB, DEMO_TITLE } from '@/constants/portalWizardHelp'

const props = defineProps({
  frame: { type: Number, default: 0 },
  initial: { type: String, default: '' },
})

const T = 'portal.notifications.tpl'
const NEW_EPISODES = 2

const { t } = useI18n()
const nameOf = title => t(`portal.wizardHelp.screens.${title.key}`)
const series = computed(() => nameOf(DEMO_TITLE.SERIES))
const bell = computed(() => [
  t(`${T}.followedSeries`, { title: series.value, n: NEW_EPISODES }, NEW_EPISODES),
  t(`${T}.awaitedFilmOut`, { title: nameOf(DEMO_TITLE.COMING) }),
])
const shown = index => ({ 'is-shown': props.frame === index })
</script>
