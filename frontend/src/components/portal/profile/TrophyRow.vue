<template>
  <!-- A click anywhere on the row unfolds it; its name is the button of the keyboard. -->
  <div
    class="ta-row"
    :data-trophy-id="ach.id"
    :class="{
      'ta-row--unlocked': ach.status === TROPHY_STATUS.UNLOCKED,
      'ta-row--progress': ach.status === TROPHY_STATUS.PROGRESS,
      'ta-row--locked': ach.status === TROPHY_STATUS.LOCKED,
      'ta-row--secret': ach.status === TROPHY_STATUS.SECRET,
      'ta-row--focused': focused,
      'ta-row--expanded': expanded,
      'ta-row--detailed': ach.has_details,
      [`ta-row--rarity-${ach.rarity}`]: ach.status !== TROPHY_STATUS.SECRET,
    }"
    @click="$emit('toggle')"
  >
    <div
      class="ta-row-icon"
      :class="[ach.status !== TROPHY_STATUS.UNLOCKED ? 'gc-trophy-icon--dim' : '']"
    >
      <span
        class="ta-row-icon-inner"
        :class="
          ach.status === TROPHY_STATUS.UNLOCKED
            ? ach.secret
              ? `gc-icon-glow gc-icon-glow--${ach.secret_theme || ach.tier_name}`
              : `gc-icon-glow gc-icon-glow--rarity-${ach.rarity}`
            : ''
        "
      >
        <component :is="icon" :size="28" />
      </span>
    </div>

    <div class="ta-row-info">
      <div class="ta-row-top">
        <h3 class="ta-row-name">
          <button
            type="button"
            class="ta-row-open"
            :aria-expanded="expanded"
            @click.stop="$emit('toggle')"
          >
            {{ $t(ach.name_key) }}
          </button>
        </h3>
        <span
          v-if="ach.status === TROPHY_STATUS.UNLOCKED"
          class="gc-trophy-rarity"
          :class="`gc-trophy-rarity--${ach.rarity}`"
        >
          {{ $t(`portal.profile.rarity.${ach.rarity}`) }}
        </span>
      </div>
      <div v-if="ach.status !== TROPHY_STATUS.SECRET" class="ta-row-desc">
        {{ description }}
      </div>
      <div v-else class="ta-row-desc">{{ $t('portal.profile.secretDescription') }}</div>
      <ul
        v-if="ach.seasonal_years?.length"
        class="ta-row-years"
        :aria-label="$t('portal.profile.trophyYears')"
      >
        <li
          v-for="year in ach.seasonal_years"
          :key="year"
          class="ta-year-badge"
          :class="`ta-year-badge--${ach.secret_theme}`"
        >
          {{ year }}
        </li>
      </ul>
      <div v-if="ach.status !== TROPHY_STATUS.SECRET && ach.threshold" class="ta-row-prog">
        <div class="ta-row-pbar">
          <div
            class="ta-row-pfill"
            :class="`gc-trophy-pfill--${ach.tier_name}`"
            :style="{
              width: Math.min(100, Math.round((100 * ach.progress) / ach.threshold)) + '%',
            }"
          />
        </div>
        <div class="ta-row-ptxt">
          {{ Math.min(ach.progress, ach.threshold) }} / {{ ach.threshold }}
        </div>
        <ChevronDown v-if="ach.has_details" class="ta-row-more" :size="16" aria-hidden="true" />
      </div>
    </div>

    <div class="ta-row-right">
      <!-- Title reward chip — always visible if the trophy grants a title.
           Locked / secret state: greyed icon only, no reward name leaked.
           Unlocked: current coloured design with name. -->
      <div
        v-if="ach.title_reward"
        class="ta-row-title-wrap"
        :class="[
          `ta-row-title-wrap--rarity-${ach.rarity}`,
          ach.category === TROPHY_CATEGORY.MASTERY ? 'ta-row-title-wrap--master' : '',
          ach.status !== TROPHY_STATUS.UNLOCKED ? 'ta-row-title-wrap--locked' : '',
        ]"
        :title="$t('portal.profile.titleReward')"
      >
        <Crown
          v-if="ach.category === TROPHY_CATEGORY.MASTERY && ach.status === TROPHY_STATUS.UNLOCKED"
          :size="14"
          class="ta-row-title-crown"
        />
        <Gift :size="13" class="ta-row-title-icon" />
        <span v-if="ach.status === TROPHY_STATUS.UNLOCKED" class="ta-row-title">
          <span class="ta-row-title-name">{{ $t(ach.title_reward) }}</span>
        </span>
      </div>
      <!-- Unique avatar effect chip — shown for every mastery trophy,
           greyed when locked. Secrets don't have mastery so no spoiler. -->
      <div
        v-if="ach.category === TROPHY_CATEGORY.MASTERY"
        class="ta-row-title-wrap ta-row-avatar-fx-wrap"
        :class="{ 'ta-row-title-wrap--locked': ach.status !== TROPHY_STATUS.UNLOCKED }"
        :title="$t('portal.profile.avatarEffectReward')"
      >
        <Sparkles :size="13" class="ta-row-title-icon" />
        <span v-if="ach.status === TROPHY_STATUS.UNLOCKED" class="ta-row-title">
          <span class="ta-row-title-name">
            {{ $t('portal.profile.avatarEffectReward') }}
          </span>
        </span>
      </div>
      <div v-if="ach.status === TROPHY_STATUS.UNLOCKED" class="ta-row-stars">
        {{ '⭐'.repeat(Math.min(6, ach.stars)) }}{{ '☆'.repeat(Math.max(0, 6 - ach.stars)) }}
      </div>
      <div class="ta-row-xp">+{{ ach.xp_reward }} XP</div>
      <div v-if="ach.status === TROPHY_STATUS.UNLOCKED && ach.unlocked_at" class="ta-row-date">
        {{ localizedDate(new Date(ach.unlocked_at)) }}
      </div>
    </div>
    <button
      v-if="ach.status === TROPHY_STATUS.UNLOCKED"
      class="ta-row-pin"
      :class="{ 'ta-row-pin--active': pinned }"
      :disabled="!pinned && pinsFull"
      :title="pinLabel"
      :aria-label="pinLabel"
      @click.stop="$emit('toggle-pin')"
    >
      <Pin :size="12" />
    </button>
    <span v-else class="ta-row-pin-spacer" aria-hidden="true"></span>
    <TrophyDetails
      v-if="ach.has_details && expanded"
      :trophy-id="ach.id"
      :unlocked="ach.status === TROPHY_STATUS.UNLOCKED"
    />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown, Crown, Gift, Pin, Sparkles } from 'lucide-vue-next'
import TrophyDetails from '@/components/portal/profile/TrophyDetails.vue'
import { TROPHY_CATEGORY, TROPHY_STATUS } from '@/constants/achievements'
import { localizedDate } from '@/utils/datetime'

const props = defineProps({
  ach: { type: Object, required: true },
  description: { type: String, default: '' },
  icon: { type: [Object, Function], required: true },
  focused: { type: Boolean, default: false },
  expanded: { type: Boolean, default: false },
  pinned: { type: Boolean, default: false },
  pinsFull: { type: Boolean, default: false },
})
defineEmits(['toggle', 'toggle-pin'])

const { t } = useI18n()
const pinLabel = computed(() =>
  t(props.pinned ? 'portal.profile.unpinBadge' : 'portal.profile.pinBadge'),
)
</script>
