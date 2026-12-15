<template>
  <!-- The viewer's own rank card: where they stand right now. -->
  <div class="dd-box wz-rank">
    <WizardAvatar size="lg" :initial="wz.initial" :src="wz.me.avatar_url" :tier="tier" />
    <div class="dd-grow">
      <span class="dd-eyebrow dd-muted">{{ $t('portal.wizard.progress.rank.label') }}</span>
      <p class="wz-rank-level">{{ $t('portal.wizard.progress.rank.level', { level }) }}</p>
      <p class="wz-rank-title">{{ $t(`portal.profile.titles.${titleKey}`) }}</p>
      <div class="dd-bar">
        <span class="dd-bar-fill dd-bar-fill--level" :style="{ width: `${percent}%` }" />
      </div>
      <p class="wz-rank-xp">{{ xpText }}</p>
    </div>
  </div>

  <div class="wz-feats">
    <div class="wz-feat wz-feat--wide">
      <span class="wz-ic wz-tone--accent">
        <Zap :size="20" aria-hidden="true" />
      </span>
      <div class="dd-grow">
        <h2 class="wz-ft">{{ $t('portal.wizard.progress.xp.title') }}</h2>
        <ul class="wz-gain">
          <li v-for="key in GAINS" :key="key">
            {{ $t(`portal.wizard.progress.xp.gains.${key}`, RATES) }}
          </li>
        </ul>
      </div>
    </div>

    <div v-for="item in BLOCKS" :key="item.key" class="wz-feat">
      <span class="wz-ic" :class="`wz-tone--${item.tone}`">
        <component :is="item.icon" :size="20" aria-hidden="true" />
      </span>
      <div class="dd-grow">
        <h2 class="wz-ft">{{ $t(`portal.wizard.progress.${item.key}.title`) }}</h2>
        <p class="wz-fd">{{ $t(`portal.wizard.progress.${item.key}.text`) }}</p>
        <p class="wz-fd">{{ $t(`portal.wizard.progress.${item.key}.more`) }}</p>
      </div>
    </div>
  </div>

  <p class="wz-cap">{{ $t('portal.wizard.progress.helpHint') }}</p>
</template>

<script setup>
import { computed, inject } from 'vue'
import { useI18n } from 'vue-i18n'
import { Crown, Trophy, Zap } from 'lucide-vue-next'
import { ONBOARDING_WIZARD_KEY } from '@/composables/portal/useOnboardingWizard'
import { levelBarPercent, titleForLevel, xpForLevel } from '@/composables/portal/useProfileXp'
import { MAX_LEVEL, MIN_LEVEL, PORTAL_XP_RATES, RANK_TIER } from '@/constants/portal'
import { localizedNumber } from '@/utils/localizedNumber'
import WizardAvatar from './WizardAvatar.vue'

// What pays XP, in the order the amounts matter: watching first, the sign-in last
// (its own amount is not settled yet, so its line carries no figure).
const GAINS = ['watch', 'request', 'trophy', 'login']
const BLOCKS = [
  { key: 'trophies', icon: Trophy, tone: 'purple' },
  { key: 'ranking', icon: Crown, tone: 'gold' },
]
// Amounts come from the server's own figures (constants/portal.ts), never typed in a text.
// `example` is what a two-hour film pays, derived from the rate rather than spelled out.
const RATES = {
  perHour: PORTAL_XP_RATES.WATCH_PER_HOUR,
  example: PORTAL_XP_RATES.WATCH_PER_HOUR * 2,
  perRequest: PORTAL_XP_RATES.REQUEST,
  dailyCap: PORTAL_XP_RATES.REQUEST_DAILY_CAP,
}

const { t } = useI18n()
const wz = inject(ONBOARDING_WIZARD_KEY)

const level = computed(() => wz.me.level || MIN_LEVEL)
const tier = computed(() => wz.me.tier || RANK_TIER.BRONZE)
const titleKey = computed(() => titleForLevel(level.value))
const percent = computed(() => levelBarPercent(level.value, wz.me.xp || 0))
// An account that reaches the last level has no « next » to show: its total alone.
const xpText = computed(() => {
  const xp = localizedNumber(wz.me.xp || 0)
  if (level.value >= MAX_LEVEL) return t('portal.wizard.progress.rank.xpMaxed', { xp })
  return t('portal.wizard.progress.rank.xp', {
    xp,
    next: localizedNumber(xpForLevel(level.value + 1)),
  })
})
</script>
