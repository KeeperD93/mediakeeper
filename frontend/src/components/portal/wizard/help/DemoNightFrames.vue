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

  <!-- 2. The « Créer un événement » window: who may come, a title, what to watch, when. -->
  <div class="wzh-frame" :class="shown(1)">
    <DemoTopBar :tab="DEMO_TAB.HOME" :initial="initial" />
    <div class="wzh-pv-ovl">
      <DemoNightWindow :press="DEMO_PRESS.KIND">
        <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.titleField') }}</span>
        <p class="wzh-pv-lfi">{{ $t('portal.wizardHelp.screens.nightName') }}</p>
        <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.media') }}</span>
        <p class="wzh-pv-lfi is-empty">{{ $t('portal.mkEvents.create.mediaPlaceholder') }}</p>
        <p class="wzh-pv-picked">
          <span>
            {{ $t('portal.wizardHelp.screens.movie') }}
            <X :size="12" />
          </span>
        </p>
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
      </DemoNightWindow>
    </div>
  </div>

  <!-- 3. The end of the window, side by side: guests when private, seats when public. -->
  <div class="wzh-frame" :class="shown(2)">
    <DemoTopBar :tab="DEMO_TAB.HOME" :initial="initial" />
    <div class="wzh-pv-ovl wzh-pv-ovl--duo">
      <DemoNightWindow :kind="EVENT_KIND.PRIVATE">
        <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.invitees') }}</span>
        <p class="wzh-pv-lfi is-empty">{{ $t('portal.mkEvents.create.inviteesPlaceholder') }}</p>
        <p class="wzh-pv-picked">
          <span v-for="guest in DEMO_NIGHT_GUESTS" :key="guest">
            {{ guest }}
            <X :size="12" />
          </span>
        </p>
        <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.comment') }}</span>
        <p class="wzh-pv-lfi is-empty">{{ $t('portal.mkEvents.create.commentPlaceholder') }}</p>
      </DemoNightWindow>
      <DemoNightWindow :press="DEMO_PRESS.SUBMIT">
        <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.capacity') }}</span>
        <p class="wzh-pv-lfp">
          <span v-for="(seats, i) in DEMO_NIGHT_SEATS" :key="seats" :class="{ 'is-on': i === 0 }">
            {{ seats }}
          </span>
        </p>
        <p class="wzh-pv-hint">{{ $t('portal.mkEvents.create.capacityHint') }}</p>
        <span class="wzh-pv-lfl">{{ $t('portal.mkEvents.create.comment') }}</span>
        <p class="wzh-pv-lfi is-empty">{{ $t('portal.mkEvents.create.commentPlaceholder') }}</p>
      </DemoNightWindow>
    </div>
  </div>

  <!-- 4. The calendar of the top bar lists it, for everyone it is open to. -->
  <div class="wzh-frame" :class="shown(3)">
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
import DemoNightWindow from './DemoNightWindow.vue'
import DemoTopBar from './DemoTopBar.vue'
import { BRAND_OWL_SRC } from '@/constants/brand'
import { EVENT_KIND } from '@/constants/events'
import {
  DEMO_DATA,
  DEMO_NIGHT_GUESTS,
  DEMO_NIGHT_SEATS,
  DEMO_PRESS,
  DEMO_TAB,
} from '@/constants/portalWizardHelp'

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
