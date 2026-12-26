<template>
  <!-- 1. Any page: the logo at the bottom right opens its menu, « Soirée ciné ». -->
  <div class="wzh-frame" :class="shown(0)">
    <div class="wzh-pv-art" />
    <DemoTopBar clear :tab="DEMO_TAB.HOME" :initial="initial" />
    <div class="wzh-pv-quick">
      <p v-for="entry in QUICK_MENU" :key="entry.title" :class="{ 'is-on wzh-prs': entry.pressed }">
        <span class="wzh-pv-quick-ic"><component :is="entry.icon" :size="18" /></span>
        <span>
          <b>{{ $t(entry.title) }}</b>
          <small>{{ $t(entry.text) }}</small>
        </span>
        <MousePointer2 v-if="entry.pressed" class="wzh-cur" :size="22" />
      </p>
    </div>
    <span class="wzh-pv-owl"><img :src="BRAND_OWL_SRC" alt="" /></span>
  </div>

  <!-- 2. The « Créer un événement » window: who may come, a title, the day, « Créer ». -->
  <div class="wzh-frame" :class="shown(1)">
    <DemoTopBar :tab="DEMO_TAB.HOME" :initial="initial" />
    <div class="wzh-pv-ovl">
      <div class="wzh-pv-dialog wzh-pv-dialog--list">
        <p class="wzh-pv-mh">
          {{ $t('portal.mkEvents.create.title') }}
          <span class="wzh-pv-close"><X :size="14" /></span>
        </p>
        <div class="wzh-pv-lf-b">
          <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.kind') }}</span>
          <p class="wzh-pv-lfp">
            <span>{{ $t('portal.mkEvents.create.private') }}</span>
            <span class="is-on">{{ $t('portal.mkEvents.create.public') }}</span>
          </p>
          <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.titleField') }}</span>
          <p class="wzh-pv-lfi">{{ $t('portal.wizardHelp.screens.nightName') }}</p>
          <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.media') }}</span>
          <p class="wzh-pv-lfi">{{ $t('portal.wizardHelp.screens.movie') }}</p>
          <div class="wzh-pv-pair">
            <div>
              <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.date') }}</span>
              <p class="wzh-pv-lfi">{{ $t('portal.wizardHelp.screens.nightDate') }}</p>
            </div>
            <div>
              <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.time') }}</span>
              <p class="wzh-pv-lfi">{{ $t('portal.wizardHelp.screens.nightTime') }}</p>
            </div>
          </div>
        </div>
        <div class="wzh-pv-mf">
          <span class="wzh-pv-lfb wzh-pv-lfb--pri wzh-prs">
            {{ $t('portal.mkEvents.create.submit') }}
            <MousePointer2 class="wzh-cur" :size="22" />
          </span>
        </div>
      </div>
    </div>
  </div>

  <!-- 3. The calendar of the top bar lists it, for everyone it is open to. -->
  <div class="wzh-frame" :class="shown(2)">
    <div class="wzh-pv-art" />
    <DemoTopBar clear calendar-on :tab="DEMO_TAB.HOME" :initial="initial" />
    <div class="wzh-pv-drop">
      <p class="wzh-pv-drop-h">{{ $t('portal.mkCalendar.upcoming') }}</p>
      <div class="wzh-pv-ev wzh-prs">
        <p class="wzh-pv-ev-d">
          <b>{{ DEMO_DATA.nightDay }}</b>
          <span>{{ $t('portal.wizardHelp.screens.nightMonth') }}</span>
          <small>{{ $t('portal.wizardHelp.screens.nightTime') }}</small>
        </p>
        <div>
          <b>{{ $t('portal.wizardHelp.screens.nightName') }}</b>
          <span class="wzh-pv-ev-k">{{ $t('portal.mkCalendar.kind.public') }}</span>
        </div>
        <MousePointer2 class="wzh-cur" :size="22" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { CalendarPlus, Dices, MessageSquare, MousePointer2, X } from 'lucide-vue-next'
import DemoTopBar from './DemoTopBar.vue'
import { BRAND_OWL_SRC } from '@/constants/brand'
import { DEMO_DATA, DEMO_TAB } from '@/constants/portalWizardHelp'

const props = defineProps({
  frame: { type: Number, default: 0 },
  initial: { type: String, default: '' },
})

// Same entries, same order as the real menu (HomeFab).
const QUICK_MENU = [
  { icon: MessageSquare, title: 'portal.chat', text: 'portal.quickMenu.chat' },
  { icon: Dices, title: 'portal.surprise.title', text: 'portal.quickMenu.surprise' },
  {
    icon: CalendarPlus,
    title: 'portal.quickMenu.nightTitle',
    text: 'portal.quickMenu.night',
    pressed: true,
  },
]

const shown = index => ({ 'is-shown': props.frame === index })
</script>
